import asyncio
import io
import json
import uuid
from contextlib import redirect_stdout
from datetime import timedelta
from unittest import mock

from asgiref.sync import async_to_sync
from django.utils import timezone

from core.models import PartialVoiceResult, Talk
from core.services.VoiceAnalysis import VoiceAnalysisError
from live.Services.AudioService import BYTES_PER_SAMPLE, SAMPLE_RATE
from live.Services.FeedbackService import FeedbackService

from .test_commands import CommandsServiceTestCase

# FeedbackService: the live voice windows of a talk being recorded. The voice
# analysis tool is mocked (it is tested in core/tests/test_voice_analysis.py);
# the scores come from VoiceScoresService with the bands in core/voice_ranges.json.


def pcm(seconds):
    return b"\x00\x00" * int(SAMPLE_RATE * seconds)


class FeedbackServiceTests(CommandsServiceTestCase):
    def setUp(self):
        super().setUp()
        self.talk = Talk.objects.create(session=self.session, status=Talk.Status.RECORDING,
                                        started_at=timezone.now() - timedelta(seconds=40))
        self.recording = self.audio.start_recording(self.session.id, self.talk.id)
        # Recording since the talk started, so the chunks below (from its start on) are current.
        self.recording.resumed_at = self.talk.started_at
        self.connections = {self.connection.key: self.connection}
        self.feedback = FeedbackService(self.audio, self.connections, min_seconds=10)
        # The session's runner (VoiceAnalysis is mocked below, so it never runs).
        self.runner = self.feedback.runners[self.session.id] = mock.MagicMock()
        patcher = mock.patch("live.Services.FeedbackService.VoiceAnalysis")
        self.tool = patcher.start().return_value
        self.addCleanup(patcher.stop)
        self.tool.get_short_analysis.side_effect = lambda path, talk, start_at, sex: PartialVoiceResult(
            talk=talk, start_at=start_at, window_length=timedelta(seconds=30),
            mean_speaking_rate=4.5, f0_range_q90_q10=40.0)

    def test_a_window_is_saved_and_sent(self):
        start_at = self.talk.started_at + timedelta(seconds=10)
        with redirect_stdout(io.StringIO()):
            async_to_sync(self.feedback.analyse)(self.session.id, self.talk.id, start_at, pcm(30))

        saved = PartialVoiceResult.objects.get(talk=self.talk)
        self.assertEqual(saved.start_at, start_at)
        self.assertIsNotNone(saved.voice_score)
        self.assertIsNotNone(saved.pace_score)
        self.assertIsNotNone(saved.pitch_variation_score)

        message = self.connection.channel.sent[-1]
        self.assertEqual(message["type"], "voice")
        self.assertEqual(message["talk_id"], str(self.talk.id))
        with self.subTest("when it was recorded, and where on the graph"):
            self.assertEqual(message["start_at"], start_at.isoformat())
            self.assertEqual(message["end_at"], (start_at + timedelta(seconds=30)).isoformat())
            self.assertEqual(message["t"], 40.0)  # its end, 40 s after the talk started
        with self.subTest("the scores and the raw values"):
            self.assertEqual(message["pace"], saved.pace_score)
            self.assertEqual(message["pitch"], saved.pitch_variation_score)
            self.assertEqual(message["speaking_rate"], 4.5)
            self.assertEqual(message["f0_range"], 40.0)

    def test_the_same_window_twice_is_saved_and_sent_once(self):
        start_at = self.talk.started_at
        with redirect_stdout(io.StringIO()):
            for _ in range(2):
                async_to_sync(self.feedback.analyse)(self.session.id, self.talk.id, start_at, pcm(30))
        self.assertEqual(PartialVoiceResult.objects.filter(talk=self.talk).count(), 1)
        self.assertEqual(len([m for m in self.connection.channel.sent if m.get("type") == "voice"]), 1)

    def test_an_ended_talks_result_is_signalled_once_it_is_there(self):
        self.talk.status = Talk.Status.PROCESSING
        self.talk.save(update_fields=["status"])
        self.feedback.watching.add(self.talk.id)
        check = async_to_sync(self.feedback.check_results)
        with self.subTest("still processing: nothing yet, still watched"):
            check()
            self.assertEqual(self.connection.channel.sent, [])
            self.assertIn(self.talk.id, self.feedback.watching)
        with self.subTest("completed: the screen is told, once"):
            Talk.objects.filter(pk=self.talk.pk).update(status=Talk.Status.COMPLETED)
            with redirect_stdout(io.StringIO()):
                check()
                check()
            self.assertEqual(self.connection.channel.sent, [
                {"type": "talk_updated", "talk_id": str(self.talk.id), "status": "COMPLETED"}])
            self.assertEqual(self.feedback.watching, set())

    def test_a_discarded_or_missing_talk_is_dropped_without_a_signal(self):
        Talk.objects.filter(pk=self.talk.pk).update(status=Talk.Status.DISCARDED)
        self.feedback.watching.update({self.talk.id, uuid.uuid4()})
        async_to_sync(self.feedback.check_results)()
        self.assertEqual(self.feedback.watching, set())
        self.assertEqual(self.connection.channel.sent, [])

    def test_a_failing_window_is_skipped(self):
        self.tool.get_short_analysis.side_effect = RuntimeError("tool crashed")
        with self.assertLogs("live.Services.FeedbackService", "WARNING"):
            async_to_sync(self.feedback.analyse)(self.session.id, self.talk.id, self.talk.started_at, pcm(30))
        self.assertFalse(PartialVoiceResult.objects.exists())
        self.assertEqual(self.connection.channel.sent, [])

    def test_the_window_is_combined_from_its_chunks(self):
        start = self.talk.started_at
        rates = iter([4.0, 5.0])
        self.tool.get_short_analysis.side_effect = lambda path, talk, start_at, sex: PartialVoiceResult(
            talk=talk, start_at=start_at, window_length=timedelta(seconds=5),
            mean_f0=120.0, f0_range_q90_q10=40.0, mean_f1=500.0, mean_f2=1500.0, mean_f3=2500.0,
            h1_h2_corrected=4.0, h1_a3_corrected=20.0, mean_speaking_rate=next(rates))
        with redirect_stdout(io.StringIO()):
            async_to_sync(self.feedback.analyse)(self.session.id, self.talk.id, start, pcm(5))
            async_to_sync(self.feedback.analyse)(self.session.id, self.talk.id, start + timedelta(seconds=5), pcm(5))

        latest = PartialVoiceResult.objects.filter(talk=self.talk).order_by("window_length").last()
        self.assertEqual((latest.start_at, latest.window_length), (start, timedelta(seconds=10)))
        self.assertEqual(latest.mean_speaking_rate, 4.5)
        # Its end is the newest chunk's end: the last audio analysed.
        self.assertEqual(self.connection.channel.sent[-1]["end_at"], (start + timedelta(seconds=10)).isoformat())
        self.assertEqual(self.tool.get_short_analysis.call_count, 2)  # each chunk analysed once

    def test_a_chunk_the_tool_cant_analyse_counts_as_time_without_syllables(self):
        start = self.talk.started_at
        results = iter([
            PartialVoiceResult(talk=Talk(pk=self.talk.id), start_at=start, window_length=timedelta(seconds=5),
                               mean_f0=120.0, f0_range_q90_q10=40.0, mean_f1=500.0, mean_f2=1500.0,
                               mean_f3=2500.0, h1_h2_corrected=4.0, h1_a3_corrected=20.0,
                               mean_speaking_rate=4.0),
            VoiceAnalysisError("silent"),
        ])

        def short_analysis(path, talk, start_at, sex):
            result = next(results)
            if isinstance(result, Exception):
                raise result
            return result

        self.tool.get_short_analysis.side_effect = short_analysis
        with redirect_stdout(io.StringIO()), self.assertLogs("live.Services.FeedbackService", "WARNING"):
            async_to_sync(self.feedback.analyse)(self.session.id, self.talk.id, start, pcm(5))
            async_to_sync(self.feedback.analyse)(self.session.id, self.talk.id, start + timedelta(seconds=5), pcm(5))

        latest = PartialVoiceResult.objects.get(talk=self.talk, window_length=timedelta(seconds=10))
        self.assertEqual(latest.mean_speaking_rate, 2.0)  # 20 syllables in 10 s
        self.assertEqual(latest.mean_f0, 120.0)  # only the analysed chunk

    def test_a_chunk_from_before_a_pause_is_dropped(self):
        self.recording.pause()
        self.recording.resume(timezone.now())
        with redirect_stdout(io.StringIO()):
            async_to_sync(self.feedback.analyse)(self.session.id, self.talk.id, self.talk.started_at, pcm(5))
        self.assertFalse(PartialVoiceResult.objects.exists())
        self.assertEqual(len(self.recording.chunks), 0)

    def test_a_window_after_the_session_finished_is_dropped(self):
        del self.feedback.runners[self.session.id]
        async_to_sync(self.feedback.analyse)(self.session.id, self.talk.id, self.talk.started_at, pcm(30))
        self.tool.get_short_analysis.assert_not_called()
        self.assertFalse(PartialVoiceResult.objects.exists())

    def test_finishing_the_session_closes_its_runner(self):
        async_to_sync(self.feedback.close_session)(self.session.id)
        self.runner.close.assert_called_once()
        self.assertNotIn(self.session.id, self.feedback.runners)
        # A session without a runner: nothing to do.
        async_to_sync(self.feedback.close_session)(uuid.uuid4())

    def test_the_wav_the_tool_gets(self):
        seen = {}

        def short_analysis(path, talk, start_at, sex):
            seen["sex"] = sex
            import wave
            with wave.open(str(path), "rb") as wav:
                seen["format"] = (wav.getnchannels(), wav.getsampwidth(), wav.getframerate())
                seen["seconds"] = wav.getnframes() / wav.getframerate()
            seen["path"] = path
            return PartialVoiceResult(talk=talk, start_at=start_at, window_length=timedelta(seconds=12))

        self.tool.get_short_analysis.side_effect = short_analysis
        self.feedback.analyse_chunk(self.runner, self.talk.id, self.talk.started_at, pcm(12), "female")
        self.assertEqual(seen["sex"], "female")
        self.assertEqual(seen["format"], (1, BYTES_PER_SAMPLE, SAMPLE_RATE))
        self.assertEqual(seen["seconds"], 12)
        self.assertFalse(seen["path"].exists())  # deleted after

    def test_a_chunk_at_each_mark_of_the_talks_clock_sent_from_10_s(self):
        start = self.recording.resumed_at

        def written(seconds, audio=0.0):
            """A frame written `seconds` after the start (or resume), with `audio` more seconds of PCM."""
            if audio:
                self.recording.write(pcm(audio), start + timedelta(seconds=seconds))
            self.feedback.audio_written(self.session.id, self.recording, start + timedelta(seconds=seconds))

        with mock.patch.object(self.feedback, "analyse", new=mock.MagicMock()) as analyse, \
                mock.patch("live.Services.FeedbackService.asyncio.create_task") as create_task, \
                redirect_stdout(io.StringIO()):
            with self.subTest("the 5 s mark: a chunk, kept but not sent before the minimum"):
                written(5.01, audio=5)
                create_task.assert_called_once()
                session_id, talk_id, _, chunk = analyse.call_args.args
                self.assertEqual((session_id, talk_id), (self.session.id, self.talk.id))
                self.assertEqual(len(chunk), len(pcm(5)))
                self.assertFalse(analyse.call_args.kwargs["send"])
            with self.subTest("between marks: nothing"):
                self.feedback.running.clear()
                written(9.98, audio=4.9)
                create_task.assert_called_once()
            with self.subTest("the 10 s mark: the audio since the last chunk, sent"):
                written(10.0, audio=0.1)
                self.assertEqual(create_task.call_count, 2)
                self.assertEqual(len(analyse.call_args.args[3]), len(pcm(5)))
                self.assertTrue(analyse.call_args.kwargs["send"])
            with self.subTest("the same mark again: nothing"):
                written(10.02)
                self.assertEqual(create_task.call_count, 2)
            with self.subTest("the 15 s mark while the last one still runs: skipped"):
                written(15.0, audio=5)
                self.assertEqual(create_task.call_count, 2)
            with self.subTest("the 20 s mark: the skipped mark's audio goes into this chunk"):
                self.feedback.running.clear()
                written(20.0, audio=5)
                self.assertEqual(create_task.call_count, 3)
                self.assertEqual(len(analyse.call_args.args[3]), len(pcm(10)))
            with self.subTest("paused and resumed: the clock starts again, sent from 10 s after the resume"):
                self.feedback.running.clear()
                self.recording.pause()
                start = start + timedelta(seconds=60)
                self.recording.resume(start)
                written(5.0, audio=5)
                self.assertEqual(create_task.call_count, 4)
                self.assertFalse(analyse.call_args.kwargs["send"])
                self.feedback.running.clear()
                written(10.0, audio=5)
                self.assertEqual(create_task.call_count, 5)
                self.assertTrue(analyse.call_args.kwargs["send"])
                self.assertEqual(len(analyse.call_args.args[3]), len(pcm(5)))

    def test_a_sessions_runner_starts_with_its_first_frame(self):
        del self.feedback.runners[self.session.id]
        with mock.patch("live.Services.FeedbackService.VoiceRunner") as runner_class, \
                mock.patch.object(self.feedback, "start_runner", new=mock.MagicMock()) as start_runner, \
                mock.patch("live.Services.FeedbackService.asyncio.create_task"):
            for _ in range(2):
                self.feedback.audio_written(self.session.id, self.recording, self.recording.resumed_at)
        runner_class.assert_called_once_with()
        start_runner.assert_called_once_with(runner_class.return_value, self.talk.id)
        self.assertIs(self.feedback.runners[self.session.id], runner_class.return_value)

    def test_the_runner_starts_with_the_speakers_sex(self):
        runner = mock.MagicMock()
        async_to_sync(self.feedback.start_runner)(runner, self.talk.id)
        expected = Talk.objects.values_list("session__speaker__sex", flat=True).get(pk=self.talk.pk)
        self.assertEqual(runner.sex, expected)
        runner.start.assert_called_once_with()

    def test_a_chunk_before_the_minimum_is_kept_not_sent(self):
        with redirect_stdout(io.StringIO()):
            async_to_sync(self.feedback.analyse)(self.session.id, self.talk.id, self.talk.started_at, pcm(5),
                                                 send=False)
        self.assertEqual(len(self.recording.chunks), 1)
        self.assertFalse(PartialVoiceResult.objects.exists())
        self.assertEqual(self.connection.channel.sent, [])

    def test_the_results_check_only_runs_while_a_talk_waits(self):
        feedback = FeedbackService(self.audio, self.connections, interval=0.01)
        Talk.objects.filter(pk=self.talk.pk).update(status=Talk.Status.PROCESSING)

        async def scenario():
            feedback.watch(self.talk.id)
            task = feedback.check_task
            await asyncio.sleep(0.05)
            self.assertFalse(task.done())  # still processing: still checking
            await Talk.objects.filter(pk=self.talk.pk).aupdate(status=Talk.Status.COMPLETED)
            await asyncio.wait_for(task, timeout=2)  # the result is in: it stops

        with redirect_stdout(io.StringIO()):
            async_to_sync(scenario)()
        self.assertEqual(feedback.watching, set())
        self.assertEqual(self.connection.channel.sent[-1]["type"], "talk_updated")
