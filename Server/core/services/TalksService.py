"""Talks inside a live session, as in the talk state machine of the logic
graphs document: start, pause, resume, finish and discard.

Only the session's trainer controls talks. Whether the devices are connected
(needed before starting or resuming) is checked by the caller, which knows the
WebRTC state; these functions only look at the database.

get_talk reads one talk with all its results, for the session's trainer and
its speaker. A session's talks come with get_session.
"""
from datetime import timedelta
from functools import partial
import uuid
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.db import IntegrityError, transaction
from django.db.models import DateTimeField, ExpressionWrapper, F, Prefetch
from django.utils import timezone

from accounts.models import User
from core.models import BoardMode, File, PartialStabilityResult, PartialVoiceResult, Session, Talk
from core.services.FilesService import ALLOWED_TYPES, EMPTY_FILE, UNSUPPORTED_TYPE, FilesService
from core.services.SessionsService import INVALID_TRANSITION, NOT_ADMIN, get_session
from core.tasks import analyse_talk, analyse_talk_stability

# Error codes (ValidationError.code) the web views and the API react to.
# NOT_ADMIN and INVALID_TRANSITION are the same codes as for sessions.
SESSION_NOT_LIVE = "session_not_live"
TALK_ALREADY_OPEN = "talk_already_open"
TALK_NOT_YOURS = "talk_not_yours"

# The stability job runs this long after End talk (held in the task queue):
# the board sends its samples in BATCHes every 2 s, after measuring them.
STABILITY_DELAY_SECONDS = 5


@transaction.atomic
def start_talk(trainer: User, session_id: uuid.UUID, board_mode: str = BoardMode.PASSIVE,
               difficulty: int = 1) -> Talk:
    """Starts a talk in one of `trainer`'s live sessions and returns it
    (RECORDING, started_at set), with the mode and difficulty the board is in
    (the live process knows them from the board and passes them; they are kept
    for the talk). Refused while the session already has a talk that is
    recording or paused."""
    if trainer.role != User.Role.ADMIN:
        raise ValidationError("Only admins can manage talks.", code=NOT_ADMIN)
    session = get_session(user=trainer, session_id=session_id)
    if session.status != Session.Status.LIVE:
        raise ValidationError(
            "Talks can only be started in a live session; this one is "
            f"{session.get_status_display().lower()}.",
            code=SESSION_NOT_LIVE)

    try:
        return Talk.objects.create(
            session=session, started_at=timezone.now(), board_mode=board_mode, difficulty=difficulty)
    except IntegrityError as exc:
        if "one_open_talk_per_session" in str(exc):
            raise ValidationError(
                "This session already has a talk going on. Finish it first.",
                code=TALK_ALREADY_OPEN) from exc
        raise


@transaction.atomic
def pause_talk(trainer: User, talk_id: uuid.UUID) -> Talk:
    """Pauses a recording talk (RECORDING -> PAUSED) and records when the
    pause started, as a TalkPause."""
    talk = _trainers_talk(trainer, talk_id)
    if talk.status != Talk.Status.RECORDING:
        raise ValidationError(
            "Only a recording talk can be paused; this one is "
            f"{talk.get_status_display().lower()}.",
            code=INVALID_TRANSITION)

    talk.status = Talk.Status.PAUSED
    talk.save(update_fields=["status"])
    talk.pauses.create(paused_at=timezone.now())
    return talk


@transaction.atomic
def resume_talk(trainer: User, talk_id: uuid.UUID) -> Talk:
    """Continues a paused talk (PAUSED -> RECORDING) and closes its pause."""
    talk = _trainers_talk(trainer, talk_id)
    if talk.status != Talk.Status.PAUSED:
        raise ValidationError(
            "Only a paused talk can be resumed; this one is "
            f"{talk.get_status_display().lower()}.",
            code=INVALID_TRANSITION)

    talk.pauses.filter(resumed_at__isnull=True).update(resumed_at=timezone.now())
    talk.status = Talk.Status.RECORDING
    talk.save(update_fields=["status"])
    return talk


@transaction.atomic
def finish_talk(trainer: User, talk_id: uuid.UUID, audio: UploadedFile | None = None,
                recording: Path | None = None) -> Talk:
    """Finishes a recording or paused talk (-> PROCESSING) and sets its
    duration: the time recorded, without the pauses. Its recordings stay on
    disk, in the folder the web, live and worker processes share
    (FILES_DIR/recordings), for the job: it chooses one,
    stores it in the file storage and analyses it, with retries. So End talk
    never waits on the file storage, and a storage that is down doesn't
    stop it. Two recordings can come with it:

    - `audio`: the browser's own recording (MediaRecorder, as it was sent:
      WebM, Ogg or MP4), kept as recordings/<talk id>.browser.<extension>
      (one from an earlier, rolled back End talk is replaced);
    - `recording`: the live process's PCM (recordings/<talk id>.pcm), which
      it confirmed it closed. Only a confirmed one may be used by the job;
      an empty one (0 bytes: paused or ended before any audio came) counts as
      none and is deleted after the commit.

    With neither, there is nothing to analyse: the talk is FAILED at once.
    Otherwise the job is queued after the commit, so the worker never looks
    for a talk that isn't saved yet. The stability job
    (analyse_talk_stability) is queued next to it, with or without a
    recording, to run STABILITY_DELAY_SECONDS later.

    The caller checks the browser's file type (FilesService.ALLOWED_TYPES)
    before anything changes; a file that doesn't fit raises unsupported_type
    or empty_file here and nothing is finished."""
    talk = _trainers_talk(trainer, talk_id)
    if talk.status not in (Talk.Status.RECORDING, Talk.Status.PAUSED):
        raise ValidationError(
            "Only a recording or paused talk can be finished; this one is "
            f"{talk.get_status_display().lower()}.",
            code=INVALID_TRANSITION)
    if audio is not None:
        extension = ALLOWED_TYPES[File.Kind.AUDIO].get(audio.content_type)
        if extension is None:
            raise ValidationError(f"Audio of type {audio.content_type} isn't accepted.", code=UNSUPPORTED_TYPE)
        if not audio.size:
            raise ValidationError("The audio file is empty.", code=EMPTY_FILE)

    talk.close(Talk.Status.PROCESSING, timezone.now())

    pcm = recording if recording is not None and recording.exists() else None
    # Paused or ended before any audio came: 0 bytes is no recording. An empty
    # WAV would only fail the analysis, so it's just deleted after the commit.
    if pcm is not None and pcm.stat().st_size == 0:
        empty_pcm, pcm = pcm, None
        transaction.on_commit(lambda: empty_pcm.unlink(missing_ok=True), robust=True)

    if audio is not None:
        recordings = Path(settings.FILES_DIR) / "recordings"
        recordings.mkdir(parents=True, exist_ok=True)
        for earlier in recordings.glob(f"{talk.id}.browser.*"):
            earlier.unlink(missing_ok=True)
        with (recordings / f"{talk.id}.browser.{extension}").open("wb") as kept:
            for chunk in audio.chunks():
                kept.write(chunk)

    # The stability job, next to the voice one: the board's samples, so with
    # or without a recording; 5 s later (held in the queue), when the board's
    # last BATCH is in.
    transaction.on_commit(partial(
        analyse_talk_stability.using(run_after=timezone.now() + timedelta(seconds=STABILITY_DELAY_SECONDS)).enqueue,
        str(talk.id)))

    if audio is None and pcm is None:
        # No recording at all: nothing to analyse, so it fails now instead of
        # waiting in PROCESSING forever.
        talk.status = Talk.Status.FAILED
        talk.save(update_fields=["status"])
        return talk
    # The job: store a recording, then analyse it. The PCM
    # only if the live process confirmed it closed it.
    transaction.on_commit(partial(analyse_talk.enqueue, str(talk.id), pcm is not None))
    return talk


@transaction.atomic
def discard_talk(trainer: User, talk_id: uuid.UUID) -> Talk:
    """Throws a talk away (-> DISCARDED) and returns it. Takes the place of
    deleting: the row stays, but its audio is deleted, since a recording the
    trainer threw away isn't kept.

    Only a talk that is completed or failed: a recording or paused one is
    refused, since the live process is still recording it (end it first),
    and so is one still processing (wait for its result, then discard it),
    so a discarded talk keeps its score. It stays in the session's list
    crossed out but doesn't count in it (get_session's talk_count).

    The audio is deleted after the commit, so a discard that is rolled back
    never loses the recording; so are the recordings End talk left on disk
    for the job, if it hasn't stored them yet. If that delete fails, the talk is still
    discarded and the error is logged; the file is left for a cleanup job.
    """
    talk = _trainers_talk(trainer, talk_id)
    if talk.status == Talk.Status.DISCARDED:
        raise ValidationError("This talk is already discarded.", code=INVALID_TRANSITION)
    if talk.status in (Talk.Status.RECORDING, Talk.Status.PAUSED):
        raise ValidationError("End the talk before discarding it.", code=INVALID_TRANSITION)
    if talk.status == Talk.Status.PROCESSING:
        raise ValidationError("Wait until the talk has been processed, then discard it.",
                              code=INVALID_TRANSITION)

    talk.status = Talk.Status.DISCARDED
    talk.save(update_fields=["status"])
    if talk.audio is not None:
        audio = talk.audio
        transaction.on_commit(lambda: FilesService().delete(audio), robust=True)
    recordings = Path(settings.FILES_DIR) / "recordings"
    leftovers = [*recordings.glob(f"{talk.id}.browser.*"), recordings / f"{talk.id}.pcm"]
    transaction.on_commit(lambda: [path.unlink(missing_ok=True) for path in leftovers], robust=True)
    return talk


# --- Read ---

def get_talk(user: User, talk_id: uuid.UUID) -> Talk:
    """The talk with its full voice and stability results and all its partial
    voice and stability results (talk.partial_voice_results.all() and
    talk.partial_stability_results.all(), in the order they end: start_at plus
    window_length, so the first voice windows of a talk, which share their
    start and grow from 10 to 30 s, come in order too), if `user` may see it:
    - admin: talks in the sessions they are the trainer of
    - speaker: talks in their own sessions
    Anything else, or a talk that doesn't exist, gives talk_not_yours (the
    same error, so the API doesn't reveal which talk ids exist).
    Discarded talks are returned too; callers check the status they need.
    """
    talks = (Talk.objects
             .select_related("full_voice_result", "full_stability_result", "session__speaker")
             .prefetch_related(
                 "pauses",
                 Prefetch("partial_voice_results", queryset=PartialVoiceResult.objects.order_by(ExpressionWrapper(
                     F("start_at") + F("window_length"), output_field=DateTimeField()))),
                 Prefetch("partial_stability_results", queryset=PartialStabilityResult.objects.order_by(
                     ExpressionWrapper(F("start_at") + F("window_length"), output_field=DateTimeField())))))
    if user.role == User.Role.ADMIN:
        talk = talks.filter(pk=talk_id, session__trainer__user=user).first()
    elif user.role == User.Role.SPEAKER:
        talk = talks.filter(pk=talk_id, session__speaker__user=user).first()
    else:
        talk = None
    if talk is None:
        raise ValidationError("This talk is not one of yours.", code=TALK_NOT_YOURS)
    return talk


def _trainers_talk(trainer: User, talk_id: uuid.UUID) -> Talk:
    """The talk, if `trainer` is an admin and it is in one of their sessions;
    raises otherwise. A missing and someone else's talk give the same error,
    so the API doesn't reveal which talk ids exist."""
    if trainer.role != User.Role.ADMIN:
        raise ValidationError("Only admins can manage talks.", code=NOT_ADMIN)
    talk = (Talk.objects.select_related("audio")
            .filter(pk=talk_id, session__trainer__user=trainer).first())
    if talk is None:
        raise ValidationError("This talk is not one of yours.", code=TALK_NOT_YOURS)
    return talk
