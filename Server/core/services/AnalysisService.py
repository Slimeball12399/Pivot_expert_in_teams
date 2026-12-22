"""The job of a finished talk, run in the background by the worker
(core/tasks.py, python manage.py ox_worker), never in a request: first its
recording stored (store_talk_audio), then analysed (analyse_talk).

The store step: End talk (TalksService.finish_talk) left the talk's
recordings on disk, in FILES_DIR/recordings: the browser's own recording
(<talk id>.browser.<extension>) and the live process's PCM (<talk id>.pcm).
The browser's is used when intact (it decodes all the way and is at most
INTACT_TOLERANCE_SECONDS shorter than the talk), else the PCM as a WAV, else
the browser's anyway (the only copy). It is stored in the file storage
(Talk.audio), and then the local files are deleted. A storage that is down
raises, so the job is tried again with the files still there.

The long analysis of the whole talk: its stored audio (Talk.audio: the
browser's WebM, Ogg or MP4, or the server's WAV) is fetched from the file
storage, converted to a WAV the voice analysis tool reads (16 kHz, mono,
16-bit: the same as the live process's recording), analysed as a whole and
scored (ScoresService); the FullVoiceResult is saved and the talk is
COMPLETED. The tool is stopped after ANALYSIS_TIMEOUT_SECONDS (settings),
which counts as a failure; core/tasks.py sets a failed talk FAILED. The windows (PartialVoiceResult) come from the live process while
the talk is recorded, not from here.
Still to come: the converted WAV kept, retries.

The stability of a finished talk (analyse_talk_stability), a job of its own
next to the voice one: the talk's board samples read from the time-series
database, measured (StabilityAnalysis), scored and saved as its
FullStabilityResult. The talk's status stays the voice job's.
"""
import shutil
import tempfile
import time
import uuid
import wave
from datetime import datetime, timedelta
from pathlib import Path

import av
from django.conf import settings
from django.core.files import File as DjangoFile
from django.db import transaction
from django.utils import timezone

from core.models import File, FullStabilityResult, FullVoiceResult, Talk
from core.services.FilesService import ALLOWED_TYPES, FilesService
from core.services.ScoresService import score_result
from core.services.StabilityAnalysis import StabilityAnalysis
from core.services.VoiceAnalysis import VoiceAnalysis, VoiceAnalysisError
from telemetry.TelemetryService import get_samples

# The WAV the voice analysis tool gets; the live process's PCM is the same
# (16 kHz, mono, 16-bit), so a WAV header is all it needs to be stored.
WAV_SAMPLE_RATE = 16000
WAV_SAMPLE_WIDTH = 2  # bytes: 16-bit
# The browser's recording counts as intact when it decodes all the way and is
# at most this many seconds shorter than the talk (its start and its pauses
# lag the server's a little).
INTACT_TOLERANCE_SECONDS = 5
# The stability job waits until this long after the talk's end before it reads
# the samples: the board sends them in BATCHes every 2 s, after measuring.
STABILITY_WAIT_SECONDS = 5
# The samples count as complete when the newest is at most this far before
# the talk's end (the board stops sending at a pause; a sample is 10 ms).
STABILITY_END_TOLERANCE_SECONDS = 1


class StabilitySamplesLate(Exception):
    """The board's samples don't reach the talk's end yet (it dropped and
    hasn't sent them again, or is slow): the job is tried again later."""


def store_talk_audio(talk_id: uuid.UUID, use_pcm: bool = True) -> None:
    """The job's first step: chooses the talk's recording from the files End
    talk left in FILES_DIR/recordings, stores it in the file storage
    (Talk.audio) and deletes the local files. `use_pcm`: the live process
    confirmed it closed the PCM (else it is neither used nor deleted).

    Nothing to do when the talk already has its audio (a retry after the
    analysis failed) or isn't PROCESSING any more (discarded). Raises, so the
    job is tried again with the files still there, when the storage fails or
    there is no recording to store."""
    talk = Talk.objects.select_related("audio").get(pk=talk_id)
    if talk.status != Talk.Status.PROCESSING or talk.audio is not None:
        return
    recordings = Path(settings.FILES_DIR) / "recordings"
    browser = next(iter(sorted(recordings.glob(f"{talk.id}.browser.*"))), None)
    pcm = recordings / f"{talk.id}.pcm"
    pcm = pcm if use_pcm and pcm.is_file() and pcm.stat().st_size > 0 else None

    # Is the browser's file intact? Decoded all the way, its length added up
    # from the audio frames (MediaRecorder's WebM carries no duration).
    intact = False
    if browser is not None:
        seconds = 0.0
        try:
            with av.open(str(browser)) as container:
                for frame in container.decode(audio=0):
                    seconds += frame.samples / frame.sample_rate
            intact = seconds >= talk.duration.total_seconds() - INTACT_TOLERANCE_SECONDS
        except Exception as error:
            # Anything PyAV can't read (not audio, cut off, no audio stream).
            print(f"The browser's recording of talk {talk.id} doesn't decode: {error}", flush=True)
        else:
            if not intact:
                print(f"The browser's recording of talk {talk.id} is {seconds:.1f} s, "
                      f"the talk {talk.duration.total_seconds():.1f} s", flush=True)

    files = FilesService()
    if browser is not None and (intact or pcm is None):
        # Its content type from its extension (the first type with it: audio/wav for wav).
        content_type = next(kind for kind, extension in ALLOWED_TYPES[File.Kind.AUDIO].items()
                            if extension == browser.suffix.lstrip("."))
        with browser.open("rb") as kept:
            audio = files.create(DjangoFile(kept, name=browser.name), File.Kind.AUDIO, content_type,
                                 talk.session_id, talk.id)
    elif pcm is not None:
        with tempfile.TemporaryFile() as wav_file:
            # wave writes the header (with the length) when it is closed; the
            # temporary file stays open for the upload.
            with wave.open(wav_file, "wb") as wav, pcm.open("rb") as samples:
                wav.setnchannels(1)
                wav.setsampwidth(WAV_SAMPLE_WIDTH)
                wav.setframerate(WAV_SAMPLE_RATE)
                while chunk := samples.read(1024 * 1024):
                    wav.writeframes(chunk)
            audio = files.create(DjangoFile(wav_file, name=f"{talk.id}.wav"), File.Kind.AUDIO, "audio/wav",
                                 talk.session_id, talk.id)
    else:
        raise VoiceAnalysisError(f"Talk {talk.id} has no recording to store in {recordings}.")

    with transaction.atomic():
        talk = Talk.objects.select_for_update().get(pk=talk.pk)
        if talk.status != Talk.Status.PROCESSING:
            # Discarded meanwhile: the stored file isn't needed.
            files.delete(audio)
            return
        talk.audio = audio
        talk.save(update_fields=["audio"])
    # Stored: the local copies aren't needed any more.
    if browser is not None:
        browser.unlink(missing_ok=True)
    if pcm is not None:
        pcm.unlink(missing_ok=True)


def analyse_talk(talk_id: uuid.UUID, sex: str | None = None) -> FullVoiceResult | None:
    """Analyses and scores the talk's stored audio as a whole, saves the
    FullVoiceResult (replacing one from an earlier attempt) and sets the talk
    COMPLETED; returns the result. `sex` ("male" or "female", the speaker's)
    goes to the tool and picks the bands of the measures that have them
    (ScoresService). None, with nothing saved,
    when the talk isn't PROCESSING any more (discarded meanwhile). Raises
    VoiceAnalysisError when the talk has no audio, the audio can't be decoded,
    or the tool fails (see VoiceAnalysis); Talk.DoesNotExist for a talk that
    isn't there."""
    talk = Talk.objects.select_related("audio").get(pk=talk_id)
    if talk.audio is None:
        raise VoiceAnalysisError(f"Talk {talk.id} has no stored audio.")

    with tempfile.TemporaryDirectory() as work:
        # A local copy first: PyAV reads it by path, the storage's file object
        # may not seek the way it needs.
        original = Path(work) / Path(talk.audio.key).name
        with FilesService().open(talk.audio) as stored, original.open("wb") as copy:
            shutil.copyfileobj(stored, copy)

        wav_path = Path(work) / f"{talk.id}.wav"
        try:
            with av.open(str(original)) as container, wave.open(str(wav_path), "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(WAV_SAMPLE_WIDTH)
                wav.setframerate(WAV_SAMPLE_RATE)
                resampler = av.AudioResampler(format="s16", layout="mono", rate=WAV_SAMPLE_RATE)
                for frame in container.decode(audio=0):
                    for resampled in resampler.resample(frame):
                        wav.writeframes(bytes(resampled.planes[0])[:resampled.samples * WAV_SAMPLE_WIDTH])
                # What the resampler still holds at the end.
                for resampled in resampler.resample(None):
                    wav.writeframes(bytes(resampled.planes[0])[:resampled.samples * WAV_SAMPLE_WIDTH])
        except av.FFmpegError as error:
            raise VoiceAnalysisError(f"The audio of talk {talk.id} can't be decoded: {error}") from error

        result = VoiceAnalysis(timeout=settings.ANALYSIS_TIMEOUT_SECONDS).get_long_analysis(wav_path, talk, sex)

    result.voice_score = score_result(result, sex=sex)["score"]
    with transaction.atomic():
        talk = Talk.objects.select_for_update().get(pk=talk.pk)
        if talk.status != Talk.Status.PROCESSING:
            return None
        FullVoiceResult.objects.filter(talk=talk).delete()
        result.talk = talk
        result.save()
        talk.status = Talk.Status.COMPLETED
        talk.save(update_fields=["status"])
    return result


def talk_end(talk: Talk) -> datetime:
    """When the talk ended (UTC): its start, the time it recorded (duration)
    and its pauses. Its board samples are stored only while it recorded, so
    from started_at to this end are exactly its own."""
    paused = sum((pause.resumed_at - pause.paused_at for pause in talk.pauses.all()
                  if pause.resumed_at is not None), start=timedelta(0))
    return talk.started_at + talk.duration + paused


def analyse_talk_stability(talk_id: uuid.UUID, wait_for_all: bool = True) -> FullStabilityResult | None:
    """Measures and scores the stability of a finished talk from its board's
    samples, saves its FullStabilityResult (replacing one from an earlier
    attempt) and returns it. The talk's status is left alone: the voice job
    decides COMPLETED or FAILED.

    Waits until STABILITY_WAIT_SECONDS after the talk's end (the board's last
    BATCH), then reads the samples from the time-series database. With
    `wait_for_all`, samples that don't reach the talk's end (within
    STABILITY_END_TOLERANCE_SECONDS) raise StabilitySamplesLate, so the job
    tries again later (a board that dropped sends them once it is back);
    without (the last attempt), what is there is measured.

    None, with nothing saved: a talk with no samples (on the last attempt),
    or a talk discarded meanwhile or not finished. Raises StabilityAnalysisError for too few samples to measure."""
    talk = Talk.objects.prefetch_related("pauses").get(pk=talk_id)
    if talk.status in (Talk.Status.RECORDING, Talk.Status.PAUSED, Talk.Status.DISCARDED):
        return None
    end = talk_end(talk)
    wait = (end + timedelta(seconds=STABILITY_WAIT_SECONDS) - timezone.now()).total_seconds()
    if wait > 0:
        time.sleep(wait)

    # When it last recorded: its end, or, if it ended while paused (closing
    # it ends that pause then), when that last pause began.
    last_pause = max(talk.pauses.all(), key=lambda pause: pause.paused_at, default=None)
    recorded_until = (last_pause.paused_at if last_pause is not None and last_pause.resumed_at is not None
                      and last_pause.resumed_at >= end else end)

    samples = get_samples(talk.session_id, talk.started_at, end)
    tolerance = timedelta(seconds=STABILITY_END_TOLERANCE_SECONDS)
    if wait_for_all and (not samples or samples[-1].time < recorded_until - tolerance):
        newest = samples[-1].time.isoformat() if samples else "none"
        raise StabilitySamplesLate(f"The board's samples of talk {talk.id} don't reach its end yet "
                                   f"(newest {newest}, it recorded until {recorded_until.isoformat()}).")
    if not samples:
        return None

    result = StabilityAnalysis().get_long_analysis(samples, talk)
    result.stability_score = score_result(result)["score"]
    with transaction.atomic():
        talk = Talk.objects.select_for_update().get(pk=talk.pk)
        if talk.status == Talk.Status.DISCARDED:
            return None
        FullStabilityResult.objects.filter(talk=talk).delete()
        result.talk = talk
        result.save()
    return result
