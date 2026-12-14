import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from asgiref.sync import async_to_sync
from django.utils import timezone

from core.models import PartialStabilityResult, Talk
from live.Services.FeedbackService import FeedbackService
from live.Services.StabilityLiveService import StabilityLiveService

from .test_commands import CommandsServiceTestCase

# StabilityLiveService: the live 5 s stability windows of a talk being
# recorded, from the samples the board gateway stores. The measures
# themselves are tested in core/tests/test_stability_analysis.py; the scores
# come from ScoresService with the bands in core/stability_ranges.json.

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def samples(start, first, last, **values):
    """Samples at 100 Hz from `first` to `last` seconds after `start` (last
    left out), with the board's microsecond clock, as the gateway hands them
    over. Steady weight 3 mm right and 4 mm front by default: 5 mm from the
    centre, not moving, level."""
    values = {"cop_x": 3.0, "cop_y": 4.0, "roll": 0.0, "pitch": 0.0, **values}
    base = (start - EPOCH) // timedelta(microseconds=1)
    return [SimpleNamespace(t_us=base + step * 10_000, **values)
            for step in range(round(first * 100), round(last * 100))]


class StabilityLiveServiceTests(CommandsServiceTestCase):
    def setUp(self):
        super().setUp()
        # A start on a whole microsecond, as the board's clock counts.
        start = timezone.now().replace(microsecond=0) - timedelta(seconds=60)
        self.talk = Talk.objects.create(session=self.session, status=Talk.Status.RECORDING, started_at=start)
        self.start = start
        self.feedback = FeedbackService({self.connection.key: self.connection})
        self.stability = StabilityLiveService(self.feedback)

    def add(self, *batches, stretch=None, talk=None):
        """The gateway storing each batch, then the windows' saving and sending awaited."""
        talk = talk or self.talk

        async def scenario():
            for batch in batches:
                self.stability.add_samples(self.session.id, talk.id, stretch or self.start, batch)
            await asyncio.gather(*self.stability.tasks)

        async_to_sync(scenario)()

    def sent(self):
        return [message for message in self.connection.channel.sent if message["type"] == "stability"]

    def test_windows_are_back_to_back_and_each_stands_alone(self):
        # Two BATCHes, 12 s: the 0-5 and 5-10 windows are done, 10-12 waits.
        self.add(samples(self.start, 0, 7), samples(self.start, 7, 12))
        saved = PartialStabilityResult.objects.filter(talk=self.talk).order_by("start_at")
        self.assertEqual([(window.start_at - self.start, window.window_length) for window in saved],
                         [(timedelta(0), timedelta(seconds=5)), (timedelta(seconds=5), timedelta(seconds=5))])
        self.assertEqual([message["end_at"] for message in self.sent()],
                         [(self.start + timedelta(seconds=5)).isoformat(),
                          (self.start + timedelta(seconds=10)).isoformat()])
        with self.subTest("the next sample past 15 s finishes the third"):
            self.add(samples(self.start, 12, 15.01))
            self.assertEqual(PartialStabilityResult.objects.filter(talk=self.talk).count(), 3)

    def test_the_message(self):
        self.add(samples(self.start, 0, 5.01))
        message = self.sent()[-1]
        self.assertEqual(set(message), {"type", "talk_id", "end_at", "stability_score", "level", "measures",
                                         "session_average", "session_best"})
        self.assertEqual(message["talk_id"], str(self.talk.id))
        with self.subTest("steady near the centre: every measure good, the score too"):
            self.assertEqual(message["level"], "good")
            self.assertEqual(set(message["measures"]), {"time_at_centre", "sway_speed", "sway_deviation"})
            self.assertAlmostEqual(message["measures"]["sway_deviation"]["value"], 5.0)
            for key, measure in message["measures"].items():
                self.assertEqual(measure["level"], "good", key)
        with self.subTest("the session so far: this window only"):
            self.assertEqual(message["session_average"], message["stability_score"])
            self.assertEqual(message["session_best"], message["stability_score"])

    def test_a_measure_is_judged_on_its_own(self):
        # Weight held 50 mm out but steady and level: the deviation is bad,
        # the other two good, whatever the score's level.
        self.add(samples(self.start, 0, 5.01, cop_x=50.0, cop_y=0.0))
        measures = self.sent()[-1]["measures"]
        self.assertEqual(measures["sway_deviation"]["level"], "bad")
        self.assertEqual(measures["time_at_centre"]["level"], "good")
        self.assertEqual(measures["sway_speed"]["level"], "good")

    def test_time_centred_and_sway_deviation_are_the_talks_average(self):
        # A window 10 mm out and level, then one 30 mm out and tilted 2 deg
        # (outside the centre zone): the talk's average is 20 mm and 50%.
        # Sway speed stays the last window's.
        self.add(samples(self.start, 0, 5, cop_x=10.0, cop_y=0.0),
                 samples(self.start, 5, 10.01, cop_x=30.0, cop_y=0.0, roll=2.0))
        measures = self.sent()[-1]["measures"]
        self.assertAlmostEqual(measures["sway_deviation"]["value"], 20, delta=0.5)
        self.assertAlmostEqual(measures["time_at_centre"]["value"], 50, delta=1)
        last = PartialStabilityResult.objects.filter(talk=self.talk).order_by("start_at").last()
        self.assertEqual(measures["sway_speed"]["value"], last.sway_speed)
        with self.subTest("each on the talk's bands: 20 mm is still good, 50% medium"):
            self.assertEqual(measures["sway_deviation"]["level"], "good")
            self.assertEqual(measures["time_at_centre"]["level"], "medium")
        with self.subTest("another talk's windows don't count"):
            other = Talk.objects.create(session=self.session, status=Talk.Status.COMPLETED,
                                        started_at=self.start - timedelta(minutes=5))
            PartialStabilityResult.objects.create(talk=other, start_at=other.started_at,
                                                  window_length=timedelta(seconds=5),
                                                  time_at_centre=0, sway_deviation=90, stability_score=10)
            self.add(samples(self.start, 10, 15.01, cop_x=20.0, cop_y=0.0))
            measures = self.sent()[-1]["measures"]
            self.assertAlmostEqual(measures["sway_deviation"]["value"], 20, delta=0.5)

    def test_the_session_average_and_best_leave_discarded_talks_out(self):
        thrown = Talk.objects.create(session=self.session, status=Talk.Status.DISCARDED,
                                     started_at=self.start - timedelta(minutes=2))
        PartialStabilityResult.objects.create(talk=thrown, start_at=thrown.started_at,
                                              window_length=timedelta(seconds=5), stability_score=0)
        earlier = Talk.objects.create(session=self.session, status=Talk.Status.COMPLETED,
                                      started_at=self.start - timedelta(minutes=1))
        PartialStabilityResult.objects.create(talk=earlier, start_at=earlier.started_at,
                                              window_length=timedelta(seconds=5), stability_score=40)
        self.add(samples(self.start, 0, 5.01))
        message = self.sent()[-1]
        self.assertAlmostEqual(message["session_average"], (40 + message["stability_score"]) / 2)
        self.assertEqual(message["session_best"], message["stability_score"])

    def test_a_new_stretch_drops_the_unfinished_window(self):
        # 3 s, then a pause: the stretch resumed at 20 s starts its own windows.
        self.add(samples(self.start, 0, 3))
        resumed = self.start + timedelta(seconds=20)
        self.add(samples(self.start, 20, 25.01), stretch=resumed)
        saved = PartialStabilityResult.objects.get(talk=self.talk)
        self.assertEqual(saved.start_at, resumed)

    def test_a_window_with_too_few_samples_is_skipped(self):
        # The board dropped for most of the first window.
        with self.assertLogs("live.Services.StabilityLiveService", "INFO"):
            self.add(samples(self.start, 0, 0.2) + samples(self.start, 5, 10.01))
        saved = PartialStabilityResult.objects.get(talk=self.talk)
        self.assertEqual(saved.start_at, self.start + timedelta(seconds=5))
        self.assertEqual(len(self.sent()), 1)

    def test_samples_sent_again_are_taken_once(self):
        self.add(samples(self.start, 0, 6))
        self.add(samples(self.start, 0, 6))  # sent again after a reconnect
        self.assertEqual(PartialStabilityResult.objects.filter(talk=self.talk).count(), 1)
        self.assertEqual(len(self.sent()), 1)
        # The unfinished window has the 5-6 s samples once.
        self.assertEqual(len(self.stability.windows[self.talk.id]["samples"]), 100)

    def test_a_forgotten_talk_drops_its_unfinished_window(self):
        self.add(samples(self.start, 0, 4))
        self.stability.forget(self.talk.id)
        self.assertNotIn(self.talk.id, self.stability.windows)

    def test_saved_but_not_sent_without_an_open_channel(self):
        self.connection.channel.readyState = "closed"
        self.add(samples(self.start, 0, 5.01))
        self.assertEqual(PartialStabilityResult.objects.filter(talk=self.talk).count(), 1)
        self.assertEqual(self.sent(), [])
