import asyncio
import io
import time
import uuid
from contextlib import redirect_stdout
from datetime import timedelta

from asgiref.sync import async_to_sync
from django.utils import timezone

from core.models import FullStabilityResult, PartialStabilityResult, Talk
from live.models import Connection
from live.Services.FeedbackService import STABILITY_WATCH_SECONDS, FeedbackService

from .test_commands import CommandsServiceTestCase

# FeedbackService: what the live services share (send, talk_info, save_window,
# forget), and the watching of ended talks' final results.


class FeedbackServiceTests(CommandsServiceTestCase):
    def setUp(self):
        super().setUp()
        self.talk = Talk.objects.create(session=self.session, status=Talk.Status.RECORDING,
                                        started_at=timezone.now() - timedelta(seconds=40))
        self.connections = {self.connection.key: self.connection}
        self.feedback = FeedbackService(self.connections)

    def test_send_needs_an_open_channel(self):
        with self.subTest("open: sent"):
            self.assertTrue(self.feedback.send(self.session.id, {"type": "x"}))
            self.assertEqual(self.connection.channel.sent, [{"type": "x"}])
        with self.subTest("not open: nothing sent"):
            self.connection.channel.readyState = "closed"
            self.assertFalse(self.feedback.send(self.session.id, {"type": "y"}))
            self.assertEqual(self.connection.channel.sent, [{"type": "x"}])
        with self.subTest("no connection"):
            self.assertFalse(self.feedback.send(uuid.uuid4(), {"type": "z"}))

    def test_send_reaches_the_trainer_and_the_phone(self):
        phone = self.make_connection(self.speaker, Connection.Kind.SPEAKER_FEEDBACK)
        self.connections[phone.key] = phone

        with self.subTest("both, by default"):
            self.assertTrue(self.feedback.send(self.session.id, {"type": "x"}))
            self.assertEqual(self.connection.channel.sent, [{"type": "x"}])
            self.assertEqual(phone.channel.sent, [{"type": "x"}])
        with self.subTest("only the kinds asked for"):
            self.assertTrue(self.feedback.send(self.session.id, {"type": "y"}, kinds=(Connection.Kind.SPEAKER_FEEDBACK,)))
            self.assertEqual(self.connection.channel.sent, [{"type": "x"}])
            self.assertEqual(phone.channel.sent, [{"type": "x"}, {"type": "y"}])
        with self.subTest("the phone's channel closed: the trainer still gets it"):
            phone.channel.readyState = "closed"
            self.assertTrue(self.feedback.send(self.session.id, {"type": "z"}))
            self.assertEqual(self.connection.channel.sent[-1], {"type": "z"})
            self.assertEqual(len(phone.channel.sent), 2)
        with self.subTest("none open: False"):
            self.connection.channel.readyState = "closed"
            self.assertFalse(self.feedback.send(self.session.id, {"type": "w"}))

    def test_talk_info_is_read_once_until_forgotten(self):
        started_at, sex = async_to_sync(self.feedback.talk_info)(self.talk.id)
        self.assertEqual(started_at, self.talk.started_at)
        self.assertEqual(sex, self.speaker.speaker_profile.sex)
        # Kept: a changed start isn't read again ...
        Talk.objects.filter(pk=self.talk.pk).update(started_at=self.talk.started_at - timedelta(hours=1))
        self.assertEqual(async_to_sync(self.feedback.talk_info)(self.talk.id)[0], self.talk.started_at)
        # ... until the talk is forgotten.
        self.feedback.forget(self.talk.id)
        self.assertEqual(async_to_sync(self.feedback.talk_info)(self.talk.id)[0],
                         self.talk.started_at - timedelta(hours=1))

    def test_the_same_window_twice_is_saved_once(self):
        def window():
            return PartialStabilityResult(talk=self.talk, start_at=self.talk.started_at,
                                          window_length=timedelta(seconds=5), stability_score=80)
        self.assertTrue(async_to_sync(self.feedback.save_window)(window()))
        self.assertFalse(async_to_sync(self.feedback.save_window)(window()))
        self.assertEqual(PartialStabilityResult.objects.filter(talk=self.talk).count(), 1)

    def wait_for(self, talk_id, since=None):
        """The talk waits for its results, as watch() starts it (without its check loop)."""
        self.feedback.watching[talk_id] = {"voice": False, "stability": False,
                                           "since": time.monotonic() if since is None else since}

    def test_an_ended_talks_result_is_signalled_once_it_is_there(self):
        self.talk.status = Talk.Status.PROCESSING
        self.talk.save(update_fields=["status"])
        self.wait_for(self.talk.id)
        check = async_to_sync(self.feedback.check_results)
        with self.subTest("still processing: nothing yet, still watched"):
            check()
            self.assertEqual(self.connection.channel.sent, [])
            self.assertIn(self.talk.id, self.feedback.watching)
        told = {"type": "talk_updated", "talk_id": str(self.talk.id), "status": "COMPLETED"}
        with self.subTest("the voice is in (completed): told, once; the stability still waited for"):
            Talk.objects.filter(pk=self.talk.pk).update(status=Talk.Status.COMPLETED)
            with redirect_stdout(io.StringIO()):
                check()
                check()
            self.assertEqual(self.connection.channel.sent, [told])
            self.assertIn(self.talk.id, self.feedback.watching)
        with self.subTest("the stability is in: told again, once, and no longer watched"):
            FullStabilityResult.objects.create(talk=self.talk, stability_score=70)
            with redirect_stdout(io.StringIO()):
                check()
                check()
            self.assertEqual(self.connection.channel.sent, [told, told])
            self.assertEqual(self.feedback.watching, {})

    def test_the_stability_can_come_first(self):
        # Still processing (the voice), but the stability job is done: told now.
        Talk.objects.filter(pk=self.talk.pk).update(status=Talk.Status.PROCESSING)
        FullStabilityResult.objects.create(talk=self.talk, stability_score=70)
        self.wait_for(self.talk.id)
        with redirect_stdout(io.StringIO()):
            async_to_sync(self.feedback.check_results)()
        self.assertEqual(self.connection.channel.sent, [
            {"type": "talk_updated", "talk_id": str(self.talk.id), "status": "PROCESSING"}])
        self.assertIn(self.talk.id, self.feedback.watching)  # the voice still to come

    def test_a_stability_result_that_never_comes_is_given_up(self):
        # Too few samples, or none: no stability result ever.
        Talk.objects.filter(pk=self.talk.pk).update(status=Talk.Status.COMPLETED)
        self.wait_for(self.talk.id, since=time.monotonic() - STABILITY_WATCH_SECONDS - 1)
        with redirect_stdout(io.StringIO()):
            async_to_sync(self.feedback.check_results)()
        self.assertEqual(self.feedback.watching, {})
        self.assertEqual(len(self.connection.channel.sent), 1)  # the voice one only

    def test_a_discarded_or_missing_talk_is_dropped_without_a_signal(self):
        Talk.objects.filter(pk=self.talk.pk).update(status=Talk.Status.DISCARDED)
        self.wait_for(self.talk.id)
        self.wait_for(uuid.uuid4())
        async_to_sync(self.feedback.check_results)()
        self.assertEqual(self.feedback.watching, {})
        self.assertEqual(self.connection.channel.sent, [])

    def test_the_results_check_only_runs_while_a_talk_waits(self):
        feedback = FeedbackService(self.connections, interval=0.01)
        Talk.objects.filter(pk=self.talk.pk).update(status=Talk.Status.PROCESSING)

        async def scenario():
            feedback.watch(self.talk.id)
            task = feedback.check_task
            await asyncio.sleep(0.05)
            self.assertFalse(task.done())  # still processing: still checking
            await Talk.objects.filter(pk=self.talk.pk).aupdate(status=Talk.Status.COMPLETED)
            await FullStabilityResult.objects.acreate(talk_id=self.talk.id, stability_score=70)
            await asyncio.wait_for(task, timeout=2)  # both results are in: it stops

        with redirect_stdout(io.StringIO()):
            async_to_sync(scenario)()
        self.assertEqual(feedback.watching, {})
        self.assertEqual(self.connection.channel.sent[-1]["type"], "talk_updated")
