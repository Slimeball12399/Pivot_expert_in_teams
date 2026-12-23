import io
from contextlib import redirect_stderr, redirect_stdout
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

from django.conf import settings
from django.test import TestCase
from django.utils import timezone

from accounts.tests.utils import make_speaker, make_trainer
from core.models import Board, FullStabilityResult, Session, Talk, TalkPause
from core.services.AnalysisService import StabilitySamplesLate, analyse_talk_stability, talk_end
from core.services.StabilityAnalysis import StabilityAnalysisError
from core.tasks import analyse_talk_stability as stability_task

# The stability of a finished talk: AnalysisService.analyse_talk_stability
# (its samples read, measured, scored, saved) and the worker's task around it.
# The time-series database is mocked (get_samples): its samples are made up
# here; the measures themselves are tested in test_stability_analysis.py.

GET_SAMPLES = "core.services.AnalysisService.get_samples"


def samples(start, end):
    """A board's samples, 100 a second from start to end (not included), the
    weight held 5 mm off centre."""
    count = int((end - start).total_seconds() * 100)
    return [SimpleNamespace(time=start + timedelta(seconds=i / 100), cop_x=3, cop_y=4, roll=0.0, pitch=0.0)
            for i in range(count)]


class StabilityJobTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        trainer = make_trainer("anne@example.com")
        speaker = make_speaker("mikkel@example.com", trainer=trainer)
        board = Board.objects.create(id=101, token="a" * 64, name="PV-0101", studio="Studio A")
        cls.session = Session.objects.create(trainer=trainer, speaker=speaker.speaker_profile,
                                             status=Session.Status.FINISHED, board=board)

    def setUp(self):
        # Ended a minute ago: 20 s recorded, a 5 s pause in the middle.
        started = timezone.now() - timedelta(seconds=85)
        self.talk = Talk.objects.create(session=self.session, status=Talk.Status.PROCESSING,
                                        started_at=started, duration=timedelta(seconds=20))
        TalkPause.objects.create(talk=self.talk, paused_at=started + timedelta(seconds=10),
                                 resumed_at=started + timedelta(seconds=15))
        self.start = started
        self.end = started + timedelta(seconds=25)


class AnalyseTalkStabilityTests(StabilityJobTestCase):
    def test_the_talks_end_counts_its_pauses(self):
        self.assertEqual(talk_end(self.talk), self.end)

    def test_measured_scored_saved_and_the_status_left_alone(self):
        with mock.patch(GET_SAMPLES, return_value=samples(self.start, self.end)) as get:
            result = analyse_talk_stability(self.talk.id)
        get.assert_called_once_with(self.session.id, self.start, self.end)
        saved = FullStabilityResult.objects.get(talk=self.talk)
        self.assertEqual(saved.pk, result.pk)
        self.assertAlmostEqual(saved.sway_deviation, 5.0)
        self.assertIsNotNone(saved.stability_score)
        self.talk.refresh_from_db()
        self.assertEqual(self.talk.status, Talk.Status.PROCESSING)  # the voice job's

    def test_a_second_run_replaces_the_first(self):
        with mock.patch(GET_SAMPLES, return_value=samples(self.start, self.end)):
            analyse_talk_stability(self.talk.id)
            analyse_talk_stability(self.talk.id)
        self.assertEqual(FullStabilityResult.objects.filter(talk=self.talk).count(), 1)

    def test_samples_that_dont_reach_the_end_yet(self):
        early = samples(self.start, self.end - timedelta(seconds=5))
        with self.subTest("tried again later"), mock.patch(GET_SAMPLES, return_value=early):
            with self.assertRaises(StabilitySamplesLate):
                analyse_talk_stability(self.talk.id)
        with self.subTest("none at all: tried again too"), mock.patch(GET_SAMPLES, return_value=[]):
            with self.assertRaises(StabilitySamplesLate):
                analyse_talk_stability(self.talk.id)
        with self.subTest("the last attempt: what is there"), mock.patch(GET_SAMPLES, return_value=early):
            self.assertIsNotNone(analyse_talk_stability(self.talk.id, wait_for_all=False))
        with self.subTest("the last attempt with none: nothing"), mock.patch(GET_SAMPLES, return_value=[]):
            FullStabilityResult.objects.all().delete()
            self.assertIsNone(analyse_talk_stability(self.talk.id, wait_for_all=False))
            self.assertFalse(FullStabilityResult.objects.exists())

    def test_a_talk_that_ended_while_paused_is_complete_at_its_pause(self):
        # Paused at 20 s and ended at 25 s: the board stopped at the pause.
        TalkPause.objects.filter(talk=self.talk).update(paused_at=self.start + timedelta(seconds=20),
                                                         resumed_at=self.end)
        with mock.patch(GET_SAMPLES, return_value=samples(self.start, self.start + timedelta(seconds=20))):
            self.assertIsNotNone(analyse_talk_stability(self.talk.id))

    def test_nothing_to_measure(self):
        for label, status in [("a discarded talk", Talk.Status.DISCARDED),
                              ("a talk still going on", Talk.Status.RECORDING)]:
            with self.subTest(label), mock.patch(GET_SAMPLES) as get:
                Talk.objects.filter(pk=self.talk.pk).update(status=status)
                self.assertIsNone(analyse_talk_stability(self.talk.id))
                get.assert_not_called()


class StabilityTaskTests(StabilityJobTestCase):
    """The worker's task: late samples raised while attempts are left (the
    backend tries again), too few or none only printed. The task's function
    is called with a stand-in context (its attempt number); what it prints
    is captured."""

    def run_task(self, attempt, returned):
        printed = io.StringIO()
        with mock.patch(GET_SAMPLES, return_value=returned), redirect_stdout(printed), \
                redirect_stderr(io.StringIO()):
            stability_task.func(SimpleNamespace(attempt=attempt), str(self.talk.id))
        return printed.getvalue()

    def test_a_success_saves_and_prints_the_scores(self):
        printed = self.run_task(1, samples(self.start, self.end))
        self.assertTrue(FullStabilityResult.objects.filter(talk=self.talk).exists())
        self.assertIn("stability score", printed)

    def test_late_samples_are_tried_again_until_the_last_attempt(self):
        early = samples(self.start, self.end - timedelta(seconds=5))
        with self.assertRaises(StabilitySamplesLate):
            self.run_task(1, early)
        self.assertFalse(FullStabilityResult.objects.exists())
        self.run_task(settings.TASK_MAX_ATTEMPTS, early)  # the last one measures what is there
        self.assertTrue(FullStabilityResult.objects.exists())

    def test_too_few_samples_are_printed_not_retried(self):
        with mock.patch("core.services.AnalysisService.StabilityAnalysis") as analysis:
            analysis.return_value.get_long_analysis.side_effect = StabilityAnalysisError("3 samples")
            printed = self.run_task(1, samples(self.start, self.end))
        self.assertIn("not measured", printed)

    def test_no_samples_on_the_last_attempt_is_printed(self):
        self.assertIn("no stability data", self.run_task(settings.TASK_MAX_ATTEMPTS, []))
