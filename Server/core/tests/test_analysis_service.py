import io
import tempfile
import wave
from datetime import timedelta
from pathlib import Path
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest import mock

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.tests.utils import make_speaker, make_trainer
from core.models import File, FullVoiceResult, Session, Talk
from core.services.AnalysisService import analyse_talk, store_talk_audio
from core.services.FilesService import FilesService
from core.services.VoiceAnalysis import VoiceAnalysisError
from core.tasks import analyse_talk as analyse_talk_task

# AnalysisService: the talk's stored audio fetched, converted to the WAV the
# tool reads, analysed, scored and saved, the talk COMPLETED. The tool itself is mocked here (it is tested in
# test_voice_analysis.py); the storage is Django's InMemoryStorage.

IN_MEMORY_STORAGES = {
    **settings.STORAGES,
    "files": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
}


def wav_bytes(rate, seconds, channels=1):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"\x10\x00" * rate * seconds * channels)
    return buffer.getvalue()


@override_settings(STORAGES=IN_MEMORY_STORAGES)
class AnalyseTalkTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        trainer = make_trainer("anne@example.com")
        speaker = make_speaker("mikkel@example.com", trainer=trainer)
        cls.session = Session.objects.create(trainer=trainer, speaker=speaker.speaker_profile,
                                             status=Session.Status.FINISHED)

    def talk_with(self, content, content_type="audio/wav"):
        talk = Talk.objects.create(session=self.session, status=Talk.Status.PROCESSING, started_at=timezone.now())
        talk.audio = FilesService().create(SimpleUploadedFile("talk", content, content_type=content_type),
                                           File.Kind.AUDIO, content_type, self.session.id, talk.id)
        talk.save(update_fields=["audio"])
        return talk

    def test_converts_to_16_khz_mono_and_runs_the_long_analysis(self):
        # A browser-like recording: 48 kHz stereo, 2 s.
        talk = self.talk_with(wav_bytes(48000, 2, channels=2))
        seen = {}

        def long_analysis(wav_path, given_talk, sex):
            with wave.open(str(wav_path), "rb") as wav:
                seen["format"] = (wav.getnchannels(), wav.getsampwidth(), wav.getframerate())
                seen["seconds"] = wav.getnframes() / wav.getframerate()
            seen["talk"] = given_talk
            return FullVoiceResult(talk=given_talk, mean_f0=120.0)

        with mock.patch("core.services.AnalysisService.VoiceAnalysis") as tool:
            tool.return_value.get_long_analysis.side_effect = long_analysis
            result = analyse_talk(talk.id)

        self.assertEqual(seen["format"], (1, 2, 16000))
        self.assertAlmostEqual(seen["seconds"], 2.0, delta=0.05)
        self.assertEqual(seen["talk"], talk)
        with self.subTest("saved, the talk completed"):
            self.assertEqual(FullVoiceResult.objects.get(talk=talk).mean_f0, 120.0)
            self.assertEqual(result.talk, talk)
            talk.refresh_from_db()
            self.assertEqual(talk.status, Talk.Status.COMPLETED)

    def test_scored_and_an_earlier_attempt_replaced(self):
        talk = self.talk_with(wav_bytes(16000, 1))
        FullVoiceResult.objects.create(talk=talk, mean_f0=99.0)
        with mock.patch("core.services.AnalysisService.VoiceAnalysis") as tool:
            tool.return_value.get_long_analysis.side_effect = lambda path, t, sex: FullVoiceResult(
                talk=t, mean_f1=525, mean_speaking_rate=4.0)
            analyse_talk(talk.id, sex="male")
        saved = FullVoiceResult.objects.get(talk=talk)  # one, the new one
        self.assertEqual(saved.mean_f1, 525)
        self.assertIsNotNone(saved.voice_score)

    def test_a_talk_no_longer_processing_is_left_alone(self):
        talk = self.talk_with(wav_bytes(16000, 1))
        Talk.objects.filter(pk=talk.pk).update(status=Talk.Status.DISCARDED)
        with mock.patch("core.services.AnalysisService.VoiceAnalysis") as tool:
            tool.return_value.get_long_analysis.side_effect = lambda path, t, sex: FullVoiceResult(talk=t)
            self.assertIsNone(analyse_talk(talk.id))
        self.assertFalse(FullVoiceResult.objects.exists())

    def test_fails_clearly(self):
        with self.subTest("no stored audio"):
            talk = Talk.objects.create(session=self.session, status=Talk.Status.PROCESSING,
                                       started_at=timezone.now())
            with self.assertRaisesMessage(VoiceAnalysisError, "has no stored audio"):
                analyse_talk(talk.id)
        with self.subTest("audio that doesn't decode"):
            talk = self.talk_with(b"not audio", content_type="audio/webm")
            with self.assertRaisesMessage(VoiceAnalysisError, "can't be decoded"):
                analyse_talk(talk.id)

    def test_the_tools_timeout_comes_from_settings(self):
        talk = self.talk_with(wav_bytes(16000, 1))
        with override_settings(ANALYSIS_TIMEOUT_SECONDS=42), \
                mock.patch("core.services.AnalysisService.VoiceAnalysis") as tool:
            tool.return_value.get_long_analysis.side_effect = lambda path, t, sex: FullVoiceResult(talk=t)
            analyse_talk(talk.id)
        tool.assert_called_once_with(timeout=42)
        talk.refresh_from_db()
        self.assertEqual(talk.status, Talk.Status.COMPLETED)


@override_settings(STORAGES=IN_MEMORY_STORAGES)
class AnalyseTalkTaskTests(TestCase):
    """The worker's task (core/tasks.py) around AnalysisService: each run
    counted, a failure printed and raised (the backend tries again), the talk
    FAILED only on the last attempt. The task's function is called directly
    with a stand-in context (its attempt number); the tool is mocked, and
    what it prints is captured."""

    @classmethod
    def setUpTestData(cls):
        trainer = make_trainer("anne@example.com")
        speaker = make_speaker("mikkel@example.com", trainer=trainer)
        cls.session = Session.objects.create(trainer=trainer, speaker=speaker.speaker_profile,
                                             status=Session.Status.FINISHED)

    def setUp(self):
        self.talk = Talk.objects.create(session=self.session, status=Talk.Status.PROCESSING,
                                        started_at=timezone.now())
        self.talk.audio = FilesService().create(
            SimpleUploadedFile("talk", wav_bytes(16000, 1), content_type="audio/wav"),
            File.Kind.AUDIO, "audio/wav", self.session.id, self.talk.id)
        self.talk.save(update_fields=["audio"])

    def run_failing(self, attempt) -> str:
        """The task's `attempt`, with the tool failing the way it does on a timeout; what it printed."""
        printed = io.StringIO()
        with mock.patch("core.services.AnalysisService.VoiceAnalysis") as tool, \
                redirect_stdout(printed), redirect_stderr(io.StringIO()), \
                self.assertRaises(VoiceAnalysisError):
            tool.return_value.get_long_analysis.side_effect = VoiceAnalysisError(
                "The voice analysis of talk.wav took longer than 300 s.")
            analyse_talk_task.func(SimpleNamespace(attempt=attempt), str(self.talk.id))
        self.talk.refresh_from_db()
        return printed.getvalue()

    def test_a_failure_with_attempts_left_is_tried_again(self):
        printed = self.run_failing(attempt=1)
        self.assertEqual(self.talk.status, Talk.Status.PROCESSING)  # the backend runs it again
        self.assertEqual(self.talk.analysis_attempts, 1)
        self.assertIn("took longer than 300 s", printed)
        self.assertIn("tried again later", printed)

    def test_the_last_attempt_fails_the_talk(self):
        printed = self.run_failing(attempt=settings.TASK_MAX_ATTEMPTS)
        self.assertEqual(self.talk.status, Talk.Status.FAILED)
        self.assertNotIn("tried again later", printed)

    def test_a_talk_discarded_meanwhile_stays_discarded(self):
        Talk.objects.filter(pk=self.talk.pk).update(status=Talk.Status.DISCARDED)
        self.run_failing(attempt=settings.TASK_MAX_ATTEMPTS)
        self.assertEqual(self.talk.status, Talk.Status.DISCARDED)

    def test_a_success_counts_the_run_and_completes_the_talk(self):
        with mock.patch("core.services.AnalysisService.VoiceAnalysis") as tool, \
                redirect_stdout(io.StringIO()):
            tool.return_value.get_long_analysis.side_effect = lambda path, t, sex: FullVoiceResult(talk=t)
            analyse_talk_task.func(SimpleNamespace(attempt=1), str(self.talk.id))
        self.talk.refresh_from_db()
        self.assertEqual(self.talk.status, Talk.Status.COMPLETED)
        self.assertEqual(self.talk.analysis_attempts, 1)


@override_settings(STORAGES=IN_MEMORY_STORAGES)
class StoreTalkAudioTests(TestCase):
    """The job's first step: the recording End talk left on disk
    (FILES_DIR/recordings) chosen, stored, the local files deleted."""

    @classmethod
    def setUpTestData(cls):
        trainer = make_trainer("anne@example.com")
        speaker = make_speaker("mikkel@example.com", trainer=trainer)
        cls.session = Session.objects.create(trainer=trainer, speaker=speaker.speaker_profile,
                                             status=Session.Status.FINISHED)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.recordings = Path(folder.name) / "recordings"
        self.recordings.mkdir()
        self.enterContext(override_settings(FILES_DIR=Path(folder.name)))
        self.talk = Talk.objects.create(session=self.session, status=Talk.Status.PROCESSING,
                                        started_at=timezone.now() - timedelta(seconds=3),
                                        duration=timedelta(seconds=3))

    def browser(self, content, extension="wav"):
        path = self.recordings / f"{self.talk.id}.browser.{extension}"
        path.write_bytes(content)
        return path

    def pcm(self, seconds=1):
        path = self.recordings / f"{self.talk.id}.pcm"
        path.write_bytes(b"\x01\x00" * 16000 * seconds)
        return path

    def store(self, **kwargs):
        with redirect_stdout(io.StringIO()):
            store_talk_audio(self.talk.id, **kwargs)
        self.talk.refresh_from_db()

    def stored(self):
        with FilesService().open(self.talk.audio) as stored:
            return self.talk.audio.content_type, stored.read()

    def test_an_intact_browser_recording_is_stored_and_both_files_deleted(self):
        browser, pcm = self.browser(wav_bytes(16000, 3)), self.pcm()
        self.store()
        self.assertEqual(self.stored(), ("audio/wav", wav_bytes(16000, 3)))
        self.assertFalse(browser.exists())
        self.assertFalse(pcm.exists())

    def test_a_broken_or_short_browser_recording_gives_way_to_the_pcm(self):
        cases = [("doesn't decode", b"not audio", "webm"), ("much shorter than the talk", wav_bytes(16000, 1), "wav")]
        for label, content, extension in cases:
            with self.subTest(label):
                Talk.objects.filter(pk=self.talk.pk).update(audio=None, duration=timedelta(seconds=60))
                browser, pcm = self.browser(content, extension), self.pcm()
                self.store()
                content_type, stored = self.stored()
                self.assertEqual(content_type, "audio/wav")
                with wave.open(io.BytesIO(stored), "rb") as wav:
                    self.assertEqual(wav.readframes(wav.getnframes()), b"\x01\x00" * 16000)  # the PCM's samples
                self.assertFalse(browser.exists())
                self.assertFalse(pcm.exists())

    def test_without_a_pcm_a_broken_browser_recording_is_stored_anyway(self):
        # The only copy.
        self.browser(b"ogg bytes", "ogg")
        self.store()
        self.assertEqual(self.stored(), ("audio/ogg", b"ogg bytes"))

    def test_an_unconfirmed_pcm_is_neither_used_nor_deleted(self):
        pcm = self.pcm()
        with self.subTest("alone: nothing to store"):
            with self.assertRaisesMessage(VoiceAnalysisError, "no recording to store"):
                self.store(use_pcm=False)
            self.assertTrue(pcm.exists())
        with self.subTest("with a browser recording: that one, the PCM left alone"):
            Talk.objects.filter(pk=self.talk.pk).update(duration=timedelta(seconds=60))
            self.browser(wav_bytes(16000, 1))  # short, but the PCM can't be used
            self.store(use_pcm=False)
            self.assertEqual(self.talk.audio.content_type, "audio/wav")
            self.assertTrue(pcm.exists())

    def test_nothing_to_store_raises_so_the_job_tries_again(self):
        with self.assertRaisesMessage(VoiceAnalysisError, "no recording to store"):
            self.store()

    def test_a_storage_failure_keeps_the_files(self):
        browser = self.browser(wav_bytes(16000, 3))
        with mock.patch("core.services.AnalysisService.FilesService.create", side_effect=OSError("MinIO down")), \
                self.assertRaises(OSError):
            self.store()
        self.assertTrue(browser.exists())
        self.assertIsNone(self.talk.audio)

    def test_nothing_to_do_once_stored_or_discarded(self):
        browser = self.browser(wav_bytes(16000, 3))
        with self.subTest("discarded meanwhile"):
            Talk.objects.filter(pk=self.talk.pk).update(status=Talk.Status.DISCARDED)
            self.store()
            self.assertIsNone(self.talk.audio)
        with self.subTest("stored already (a retry after the analysis failed)"):
            Talk.objects.filter(pk=self.talk.pk).update(status=Talk.Status.PROCESSING)
            self.store()
            first = self.talk.audio
            self.browser(wav_bytes(16000, 2))
            self.store()
            self.assertEqual(self.talk.audio, first)
