import uuid
from unittest import mock
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.tests.utils import make_speaker, make_trainer
from core.models import File, FullVoiceResult, PartialVoiceResult, Session, Talk
from core.services.FilesService import EMPTY_FILE, UNSUPPORTED_TYPE, FilesService
from core.services.SessionsService import INVALID_TRANSITION, NOT_ADMIN, SESSION_NOT_YOURS
from core.services.TalksService import (
    SESSION_NOT_LIVE,
    STABILITY_DELAY_SECONDS,
    TALK_ALREADY_OPEN,
    TALK_NOT_YOURS,
    discard_talk,
    finish_talk,
    get_talk,
    pause_talk,
    resume_talk,
    start_talk,
)

# The rules of TalksService: the talk state machine (start, pause, resume,
# finish, discard), that only the session's trainer controls talks, and the
# pause bookkeeping behind a talk's duration, and reading talks with their
# voice results.
# Storing the audio itself is tested in test_files_service.py.

IN_MEMORY_STORAGES = {
    **settings.STORAGES,
    "files": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
}


class TalkServiceTestCase(TestCase):
    """Shared data and helpers for the talk tests below."""

    @classmethod
    def setUpTestData(cls):
        cls.trainer = make_trainer("anne@example.com")
        cls.speaker = make_speaker("mikkel@example.com", cls.trainer).speaker_profile
        # A second speaker of Anne's, for a second live session (one live session per speaker).
        cls.second_speaker = make_speaker("sofie@example.com", cls.trainer).speaker_profile
        cls.other_trainer = make_trainer("bo@example.com")

    def setUp(self):
        self.live = self.make_session()

    def make_session(self, status=Session.Status.LIVE, *, speaker=None):
        """One of Anne's sessions, made straight in the database."""
        return Session.objects.create(
            trainer=self.trainer, speaker=speaker or self.speaker, status=status,
            started_at=timezone.now() if status == Session.Status.LIVE else None)

    def make_talk(self, status=Talk.Status.RECORDING, *, session=None, minutes_ago=10):
        """A talk started `minutes_ago` minutes ago, by default in self.live.
        A session holds one recording or paused talk at a time."""
        return Talk.objects.create(
            session=session or self.live, status=status,
            started_at=timezone.now() - timedelta(minutes=minutes_ago))

    def assertRaisesCode(self, code, func, **kwargs):
        with self.assertRaises(ValidationError) as ctx:
            func(**kwargs)
        self.assertEqual(ctx.exception.code, code)


class StartTalkTests(TalkServiceTestCase):
    def test_starts_a_recording_talk(self):
        talk = start_talk(trainer=self.trainer.user, session_id=self.live.pk)

        self.assertEqual(talk.session, self.live)
        self.assertEqual(talk.status, Talk.Status.RECORDING)
        self.assertIsNotNone(talk.started_at)
        self.assertIsNone(talk.duration)

    def test_rejects(self):
        live = self.live
        waiting = self.make_session(Session.Status.NOT_STARTED)
        cases = [
            ("a speaker", NOT_ADMIN, self.speaker.user, live.pk),
            ("another trainer", SESSION_NOT_YOURS, self.other_trainer.user, live.pk),
            ("a session that doesn't exist", SESSION_NOT_YOURS, self.trainer.user, uuid.uuid4()),
            ("a session that isn't live", SESSION_NOT_LIVE, self.trainer.user, waiting.pk),
        ]
        for label, code, user, session_id in cases:
            with self.subTest(label):
                self.assertRaisesCode(code, start_talk, trainer=user, session_id=session_id)

        self.assertFalse(Talk.objects.exists())

    def test_one_talk_at_a_time(self):
        session = self.live
        talk = self.make_talk()

        for status in (Talk.Status.RECORDING, Talk.Status.PAUSED):
            with self.subTest(f"refused while one is {status.lower()}"):
                Talk.objects.filter(pk=talk.pk).update(status=status)
                self.assertRaisesCode(TALK_ALREADY_OPEN, start_talk,
                                      trainer=self.trainer.user, session_id=session.pk)

        with self.subTest("allowed once the open one is finished"):
            Talk.objects.filter(pk=talk.pk).update(status=Talk.Status.PROCESSING)
            start_talk(trainer=self.trainer.user, session_id=session.pk)
            self.assertEqual(session.talks.count(), 2)


class PauseAndResumeTalkTests(TalkServiceTestCase):
    def test_pause_and_resume(self):
        talk = self.make_talk()

        with self.subTest("pause: paused, with a pause going on"):
            paused = pause_talk(trainer=self.trainer.user, talk_id=talk.pk)
            self.assertEqual(paused.status, Talk.Status.PAUSED)
            self.assertEqual(talk.pauses.filter(resumed_at__isnull=True).count(), 1)

        with self.subTest("resume: recording again, and the pause is closed"):
            resumed = resume_talk(trainer=self.trainer.user, talk_id=talk.pk)
            self.assertEqual(resumed.status, Talk.Status.RECORDING)
            self.assertFalse(talk.pauses.filter(resumed_at__isnull=True).exists())

        with self.subTest("a second pause is its own row"):
            pause_talk(trainer=self.trainer.user, talk_id=talk.pk)
            self.assertEqual(talk.pauses.count(), 2)

    def test_rejects(self):
        recording = self.make_talk()
        paused = self.make_talk(
            Talk.Status.PAUSED, session=self.make_session(speaker=self.second_speaker))
        cases = [
            ("pause, as a speaker", pause_talk, NOT_ADMIN, self.speaker.user, recording.pk),
            ("pause, as another trainer", pause_talk, TALK_NOT_YOURS, self.other_trainer.user, recording.pk),
            ("pause, a talk that doesn't exist", pause_talk, TALK_NOT_YOURS, self.trainer.user, uuid.uuid4()),
            ("pause, a talk that is already paused", pause_talk, INVALID_TRANSITION, self.trainer.user, paused.pk),
            ("resume, as a speaker", resume_talk, NOT_ADMIN, self.speaker.user, paused.pk),
            ("resume, as another trainer", resume_talk, TALK_NOT_YOURS, self.other_trainer.user, paused.pk),
            ("resume, a talk that isn't paused", resume_talk, INVALID_TRANSITION, self.trainer.user, recording.pk),
        ]
        for label, func, code, user, talk_id in cases:
            with self.subTest(label):
                self.assertRaisesCode(code, func, trainer=user, talk_id=talk_id)

        recording.refresh_from_db()
        paused.refresh_from_db()
        self.assertEqual(recording.status, Talk.Status.RECORDING)
        self.assertEqual(paused.status, Talk.Status.PAUSED)


class FinishTalkTests(TalkServiceTestCase):
    """End talk keeps the recordings on disk (FILES_DIR/recordings) for the
    job, which stores and analyses them (test_analysis_service.py)."""

    def setUp(self):
        super().setUp()
        import tempfile

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.recordings = Path(folder.name) / "recordings"
        self.enterContext(override_settings(FILES_DIR=Path(folder.name)))

    def pcm_file(self, seconds=1):
        """A PCM file as the live process writes it: 16 kHz mono 16-bit."""
        import tempfile

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        pcm = Path(folder.name) / "talk.pcm"
        pcm.write_bytes(b"\x01\x00" * 16000 * seconds)
        return pcm

    def wav_upload(self, seconds):
        """A WAV the way a browser file comes in: decodable audio, `seconds` long."""
        import io
        import wave

        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            wav.writeframes(b"\x00\x00" * 16000 * seconds)
        return SimpleUploadedFile("talk.wav", buffer.getvalue(), content_type="audio/wav")

    def talk_of(self, seconds):
        """A talk going on for `seconds` seconds."""
        return Talk.objects.create(session=self.live, status=Talk.Status.RECORDING,
                                   started_at=timezone.now() - timedelta(seconds=seconds))

    def finish(self, talk, **kwargs):
        """finish_talk with the commit's callbacks run and the job mocked: (the talk, the mocked job)."""
        with mock.patch("core.services.TalksService.analyse_talk") as job, \
                self.captureOnCommitCallbacks(execute=True):
            finished = finish_talk(trainer=self.trainer.user, talk_id=talk.pk, **kwargs)
        return finished, job

    def test_keeps_the_browsers_recording_for_the_job(self):
        talk = self.talk_of(seconds=3)
        audio = SimpleUploadedFile("talk.webm", b"webm bytes", content_type="audio/webm")
        finished, job = self.finish(talk, audio=audio)
        self.assertEqual(finished.status, Talk.Status.PROCESSING)
        self.assertEqual((self.recordings / f"{talk.id}.browser.webm").read_bytes(), b"webm bytes")
        talk.refresh_from_db()
        self.assertIsNone(talk.audio)  # stored by the job, not by End talk
        job.enqueue.assert_called_once_with(str(talk.id), False)  # no PCM confirmed

    def test_a_confirmed_pcm_goes_to_the_job_untouched(self):
        pcm = self.pcm_file()
        talk = self.talk_of(seconds=3)
        finished, job = self.finish(talk, recording=pcm)
        self.assertEqual(finished.status, Talk.Status.PROCESSING)
        job.enqueue.assert_called_once_with(str(talk.id), True)
        self.assertTrue(pcm.exists())  # the job deletes it once stored

    def test_the_job_is_queued_after_the_commit(self):
        talk = self.talk_of(seconds=3)
        with mock.patch("core.services.TalksService.analyse_talk") as job:
            with self.captureOnCommitCallbacks(execute=False) as callbacks:
                finish_talk(trainer=self.trainer.user, talk_id=talk.pk, audio=self.wav_upload(seconds=3))
            job.enqueue.assert_not_called()  # not before the commit
            for callback in callbacks:
                callback()
        job.enqueue.assert_called_once_with(str(talk.id), False)

    def test_an_earlier_browser_file_of_the_talk_is_replaced(self):
        # Left by an End talk that was rolled back.
        talk = self.talk_of(seconds=3)
        self.recordings.mkdir(parents=True)
        (self.recordings / f"{talk.id}.browser.ogg").write_bytes(b"old")
        self.finish(talk, audio=SimpleUploadedFile("talk.webm", b"new", content_type="audio/webm"))
        self.assertFalse((self.recordings / f"{talk.id}.browser.ogg").exists())
        self.assertEqual((self.recordings / f"{talk.id}.browser.webm").read_bytes(), b"new")

    def test_the_stability_job_is_queued_5_s_later_with_or_without_a_recording(self):
        for label, kwargs in [("with a recording", {"audio": self.wav_upload(seconds=3)}), ("without", {})]:
            with self.subTest(label), mock.patch("core.services.TalksService.analyse_talk_stability") as job:
                talk = self.talk_of(seconds=3)
                before = timezone.now()
                self.finish(talk, **kwargs)
                run_after = job.using.call_args.kwargs["run_after"]
                self.assertEqual(round((run_after - before).total_seconds()), STABILITY_DELAY_SECONDS)
                job.using.return_value.enqueue.assert_called_once_with(str(talk.id))

    def test_no_audio_at_all_fails_the_talk(self):
        talk = self.talk_of(seconds=3)
        finished, job = self.finish(talk)
        job.enqueue.assert_not_called()
        talk.refresh_from_db()
        self.assertEqual((finished.status, talk.status), (Talk.Status.FAILED, Talk.Status.FAILED))
        self.assertIsNotNone(talk.duration)

    def test_an_empty_pcm_counts_as_no_recording(self):
        # Paused or ended before any audio came: a 0-byte file, never used, always deleted.
        with self.subTest("alone: FAILED, no job, the file deleted"):
            pcm = self.pcm_file(seconds=0)
            talk = self.talk_of(seconds=3)
            finished, job = self.finish(talk, recording=pcm)
            self.assertEqual(finished.status, Talk.Status.FAILED)
            job.enqueue.assert_not_called()
            self.assertFalse(pcm.exists())
        with self.subTest("with a browser recording: the job, without the PCM; the file deleted"):
            pcm = self.pcm_file(seconds=0)
            talk = self.talk_of(seconds=3)
            finished, job = self.finish(talk, audio=self.wav_upload(seconds=3), recording=pcm)
            self.assertEqual(finished.status, Talk.Status.PROCESSING)
            job.enqueue.assert_called_once_with(str(talk.id), False)
            self.assertFalse(pcm.exists())
            self.assertTrue((self.recordings / f"{talk.id}.browser.wav").exists())

    def test_a_browser_file_that_doesnt_fit_finishes_nothing(self):
        talk = self.talk_of(seconds=3)
        cases = [
            ("not audio we take", SimpleUploadedFile("notes.txt", b"text", content_type="text/plain"), UNSUPPORTED_TYPE),
            ("empty", SimpleUploadedFile("talk.webm", b"", content_type="audio/webm"), EMPTY_FILE),
        ]
        for label, upload, code in cases:
            with self.subTest(label):
                self.assertRaisesCode(code, finish_talk, trainer=self.trainer.user, talk_id=talk.pk, audio=upload)
                talk.refresh_from_db()
                self.assertEqual(talk.status, Talk.Status.RECORDING)

    def test_duration_leaves_out_the_pauses(self):
        with self.subTest("recording: the whole time since the start"):
            talk = self.make_talk(minutes_ago=10)
            finished = finish_talk(trainer=self.trainer.user, talk_id=talk.pk)
            self.assertEqual(finished.status, Talk.Status.FAILED)  # no audio in this test
            self.assertAlmostEqual(finished.duration.total_seconds(), 10 * 60, delta=5)

        with self.subTest("paused: a 2 minute pause and the 1 minute one going on are left out"):
            talk = self.make_talk(Talk.Status.PAUSED, minutes_ago=10)
            now = timezone.now()
            talk.pauses.create(paused_at=now - timedelta(minutes=6), resumed_at=now - timedelta(minutes=4))
            talk.pauses.create(paused_at=now - timedelta(minutes=1))

            finished = finish_talk(trainer=self.trainer.user, talk_id=talk.pk)

            self.assertEqual(finished.status, Talk.Status.FAILED)  # no audio in this test
            self.assertAlmostEqual(finished.duration.total_seconds(), 7 * 60, delta=5)
            self.assertFalse(talk.pauses.filter(resumed_at__isnull=True).exists())

    def test_rejects(self):
        recording = self.make_talk()
        processing = self.make_talk(Talk.Status.PROCESSING)
        cases = [
            ("a speaker", NOT_ADMIN, self.speaker.user, recording.pk),
            ("another trainer", TALK_NOT_YOURS, self.other_trainer.user, recording.pk),
            ("a talk that is already finished", INVALID_TRANSITION, self.trainer.user, processing.pk),
        ]
        for label, code, user, talk_id in cases:
            with self.subTest(label):
                self.assertRaisesCode(code, finish_talk, trainer=user, talk_id=talk_id)

        recording.refresh_from_db()
        self.assertEqual(recording.status, Talk.Status.RECORDING)
        self.assertIsNone(recording.duration)


@override_settings(STORAGES=IN_MEMORY_STORAGES)
class DiscardTalkTests(TalkServiceTestCase):
    def test_discards_and_deletes_the_audio(self):
        talk = self.make_talk(Talk.Status.COMPLETED)
        files = FilesService()
        audio = files.create(
            SimpleUploadedFile("talk.wav", b"RIFF fake wav bytes", content_type="audio/wav"),
            kind=File.Kind.AUDIO, content_type="audio/wav",
            session_id=talk.session_id, talk_id=talk.pk)
        Talk.objects.filter(pk=talk.pk).update(audio=audio)

        # The audio is deleted after the commit, so run the on_commit callbacks.
        with self.captureOnCommitCallbacks(execute=True):
            discarded = discard_talk(trainer=self.trainer.user, talk_id=talk.pk)

        self.assertEqual(discarded.status, Talk.Status.DISCARDED)
        self.assertFalse(File.objects.filter(pk=audio.pk).exists())
        self.assertFalse(files.storage.exists(audio.key))
        talk.refresh_from_db()
        self.assertIsNone(talk.audio)

    def test_the_recordings_left_for_the_job_are_deleted(self):
        import tempfile

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        recordings = Path(folder.name) / "recordings"
        recordings.mkdir()
        # A job that failed on its last attempt can leave them (it couldn't store one).
        talk = self.make_talk(Talk.Status.FAILED)
        browser, pcm = recordings / f"{talk.id}.browser.webm", recordings / f"{talk.id}.pcm"
        browser.write_bytes(b"webm")
        pcm.write_bytes(b"\x01\x00")
        with override_settings(FILES_DIR=Path(folder.name)), self.captureOnCommitCallbacks(execute=True):
            discard_talk(trainer=self.trainer.user, talk_id=talk.pk)
        self.assertFalse(browser.exists())
        self.assertFalse(pcm.exists())

    def test_a_completed_or_failed_talk_can_be_discarded_and_keeps_its_score(self):
        for status in (Talk.Status.COMPLETED, Talk.Status.FAILED):
            with self.subTest(status):
                talk = self.make_talk(status)
                FullVoiceResult.objects.create(talk=talk, voice_score=64.0)
                discarded = discard_talk(trainer=self.trainer.user, talk_id=talk.pk)
                self.assertEqual(discarded.status, Talk.Status.DISCARDED)
                # The session page still shows it, crossed out, with its score.
                self.assertEqual(FullVoiceResult.objects.get(talk=talk).voice_score, 64.0)

    def test_a_talk_still_processing_cant_be_discarded(self):
        # Wait for its result, so a discarded talk always keeps its score.
        talk = self.make_talk(Talk.Status.PROCESSING)
        self.assertRaisesCode(INVALID_TRANSITION, discard_talk,
                              trainer=self.trainer.user, talk_id=talk.pk)
        talk.refresh_from_db()
        self.assertEqual(talk.status, Talk.Status.PROCESSING)

    def test_a_talk_going_on_cant_be_discarded(self):
        # The live process is still recording it: End talk first.
        for status in (Talk.Status.RECORDING, Talk.Status.PAUSED):
            with self.subTest(status):
                talk = self.make_talk(status)
                self.assertRaisesCode(INVALID_TRANSITION, discard_talk,
                                      trainer=self.trainer.user, talk_id=talk.pk)
                talk.refresh_from_db()
                self.assertEqual(talk.status, status)
                talk.delete()  # one open talk per session: room for the next case

    def test_rejects(self):
        recording = self.make_talk()
        discarded = self.make_talk(Talk.Status.DISCARDED)
        cases = [
            ("a speaker", NOT_ADMIN, self.speaker.user, recording.pk),
            ("another trainer", TALK_NOT_YOURS, self.other_trainer.user, recording.pk),
            ("a talk that is already discarded", INVALID_TRANSITION, self.trainer.user, discarded.pk),
        ]
        for label, code, user, talk_id in cases:
            with self.subTest(label):
                self.assertRaisesCode(code, discard_talk, trainer=user, talk_id=talk_id)

        recording.refresh_from_db()
        self.assertEqual(recording.status, Talk.Status.RECORDING)


class GetTalkTests(TalkServiceTestCase):
    def test_gets_the_talk_with_its_results_in_time_order(self):
        talk = self.make_talk(Talk.Status.COMPLETED)
        FullVoiceResult.objects.create(talk=talk, voice_score=6.0)
        # Saved out of order, read back in time order.
        for seconds in (10, 0, 5):
            PartialVoiceResult.objects.create(
                talk=talk, start_at=talk.started_at + timedelta(seconds=seconds),
                window_length=timedelta(seconds=30))

        for label, user in [("the trainer", self.trainer.user), ("the speaker", self.speaker.user)]:
            with self.subTest(label):
                found = get_talk(user=user, talk_id=talk.pk)

                with self.assertNumQueries(0):
                    self.assertEqual(found.full_voice_result.voice_score, 6.0)
                    starts = [p.start_at - talk.started_at
                              for p in found.partial_voice_results.all()]
                self.assertEqual(starts, [timedelta(seconds=s) for s in (0, 5, 10)])

    def test_the_windows_come_in_the_order_they_end(self):
        # A talk's first windows share their start and grow (10, 15, 20 ... s);
        # saved out of order, they come back by their end.
        talk = self.make_talk(Talk.Status.COMPLETED)
        for seconds in (25, 10, 30, 15, 20):
            PartialVoiceResult.objects.create(talk=talk, start_at=talk.started_at,
                                              window_length=timedelta(seconds=seconds))
        PartialVoiceResult.objects.create(talk=talk, start_at=talk.started_at + timedelta(seconds=5),
                                          window_length=timedelta(seconds=30))
        found = get_talk(user=self.trainer.user, talk_id=talk.pk)
        ends = [(p.start_at + p.window_length - talk.started_at).total_seconds()
                for p in found.partial_voice_results.all()]
        self.assertEqual(ends, [10, 15, 20, 25, 30, 35])

    def test_a_talk_without_results(self):
        found = get_talk(user=self.trainer.user, talk_id=self.make_talk().pk)

        self.assertIsNone(getattr(found, "full_voice_result", None))
        self.assertEqual(list(found.partial_voice_results.all()), [])

    def test_rejects(self):
        talk = self.make_talk()
        cases = [
            ("another trainer", self.other_trainer.user, talk.pk),
            ("another speaker", self.second_speaker.user, talk.pk),
            ("a talk that doesn't exist", self.trainer.user, uuid.uuid4()),
        ]
        for label, user, talk_id in cases:
            with self.subTest(label):
                self.assertRaisesCode(TALK_NOT_YOURS, get_talk, user=user, talk_id=talk_id)
