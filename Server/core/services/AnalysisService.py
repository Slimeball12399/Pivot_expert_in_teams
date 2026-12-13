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
scored (VoiceScoresService); the FullVoiceResult is saved and the talk is
COMPLETED. The tool is stopped after ANALYSIS_TIMEOUT_SECONDS (settings),
which counts as a failure; core/tasks.py sets a failed talk FAILED. The windows (PartialVoiceResult) come from the live process while
the talk is recorded (live/Services/FeedbackService.py), not from here.
Still to come: the converted WAV kept, retries.
"""
import shutil
import tempfile
import uuid
import wave
from pathlib import Path

import av
from django.conf import settings
from django.core.files import File as DjangoFile
from django.db import transaction

from core.models import File, FullVoiceResult, Talk
from core.services.FilesService import ALLOWED_TYPES, FilesService
from core.services.VoiceScoresService import score_result
from core.services.VoiceAnalysis import VoiceAnalysis, VoiceAnalysisError

# The WAV the voice analysis tool gets; the live process's PCM is the same
# (16 kHz, mono, 16-bit), so a WAV header is all it needs to be stored.
WAV_SAMPLE_RATE = 16000
WAV_SAMPLE_WIDTH = 2  # bytes: 16-bit
# The browser's recording counts as intact when it decodes all the way and is
# at most this many seconds shorter than the talk (its start and its pauses
# lag the server's a little).
INTACT_TOLERANCE_SECONDS = 5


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
    (VoiceScoresService). None, with nothing saved,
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

    result.voice_score = score_result(result, sex=sex)["voice_score"]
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
