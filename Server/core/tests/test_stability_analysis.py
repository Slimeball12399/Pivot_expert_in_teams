from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from django.test import SimpleTestCase

from core.models import FullStabilityResult, PartialStabilityResult
from core.services.ScoresService import score_result
from core.services.StabilityAnalysis import (
    CENTRE_ZONE_DEG,
    MIN_SAMPLES,
    StabilityAnalysis,
    StabilityAnalysisError,
)

# StabilityAnalysis: each measure of the stability measures document on made-up
# samples (100 a second) whose answer is known. Nothing is saved: the results
# are unsaved models, the talk None.

START = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)


def sample(seconds, cop_x=0.0, cop_y=0.0, roll=0.0, pitch=0.0):
    """A sample as the time-series database has it (StabilitySample's fields)."""
    return SimpleNamespace(time=START + timedelta(seconds=seconds), cop_x=cop_x, cop_y=cop_y,
                           roll=roll, pitch=pitch)


def run(seconds, **values):
    """`seconds` of samples at 100 Hz, each with the same values, or values
    from functions of the time (e.g. cop_x=lambda t: 20 * t)."""
    return [sample(i / 100, **{name: value(i / 100) if callable(value) else value
                               for name, value in values.items()})
            for i in range(round(seconds * 100))]


class ShortAnalysisTests(SimpleTestCase):
    def short(self, samples):
        return StabilityAnalysis().get_short_analysis(samples, None, START, timedelta(seconds=5))

    def test_a_window_result(self):
        result = self.short(run(5, cop_x=3, cop_y=4))
        self.assertIsInstance(result, PartialStabilityResult)
        self.assertEqual((result.start_at, result.window_length), (START, timedelta(seconds=5)))
        self.assertIsNone(result.stability_score)  # the caller scores it

    def test_sway_deviation_is_the_distance_from_the_board_centre(self):
        # Weight held 3 mm right, 4 mm front: 5 mm from the centre, not moving.
        result = self.short(run(5, cop_x=3, cop_y=4))
        self.assertAlmostEqual(result.sway_deviation, 5.0)
        self.assertAlmostEqual(result.sway_speed, 0.0)
        self.assertAlmostEqual(result.max_deviation, 5.0)

    def test_max_deviation_is_the_furthest_out(self):
        # Leaning slowly out to 30 mm right and back: on average much less, at most 30.
        result = self.short(run(5, cop_x=lambda t: 30 * (1 - abs(t - 2.5) / 2.5)))
        self.assertAlmostEqual(result.max_deviation, 30, delta=0.5)
        self.assertLess(result.sway_deviation, 20)
        # Shown, not scored: the scoring has no bands for it.
        self.assertNotIn("max_deviation", score_result(result)["measures"])

    def test_sway_speed_is_distance_over_time(self):
        # Moving right at 20 mm/s.
        result = self.short(run(5, cop_x=lambda t: 20 * t))
        self.assertAlmostEqual(result.sway_speed, 20, delta=0.5)

    def test_no_speed_across_a_gap(self):
        # Still for 2 s, then 1 s missing, then still again 50 mm to the right:
        # the jump across the gap isn't movement.
        samples = run(2) + [sample(3 + i / 100, cop_x=50) for i in range(200)]
        self.assertAlmostEqual(self.short(samples).sway_speed, 0.0)

    def test_time_at_centre(self):
        cases = [
            ("level the whole time", 0.0, 100.0),
            ("tilted past the centre zone", CENTRE_ZONE_DEG + 0.5, 0.0),
        ]
        for label, roll, expected in cases:
            with self.subTest(label):
                self.assertEqual(self.short(run(5, roll=roll)).time_at_centre, expected)
        with self.subTest("half and half"):
            samples = run(2.5) + [sample(2.5 + i / 100, roll=3) for i in range(250)]
            self.assertAlmostEqual(self.short(samples).time_at_centre, 50, delta=2)

    def test_too_few_samples(self):
        with self.assertRaises(StabilityAnalysisError):
            self.short(run((MIN_SAMPLES - 1) / 100))

    def test_live_samples_with_board_time(self):
        # The gateway's samples have t_us (the board's microseconds), not time.
        samples = [SimpleNamespace(t_us=int((START.timestamp() + i / 100) * 1_000_000),
                                   cop_x=3, cop_y=4, roll=0.0, pitch=0.0) for i in range(500)]
        self.assertAlmostEqual(self.short(samples).sway_deviation, 5.0)


class LongAnalysisTests(SimpleTestCase):
    def long(self, samples):
        return StabilityAnalysis().get_long_analysis(samples, None)

    def test_a_talk_result_with_every_measure(self):
        result = self.long(run(10, cop_x=lambda t: 10 * (t % 2), roll=0.5))
        self.assertIsInstance(result, FullStabilityResult)
        for field in ["time_at_centre", "sway_deviation", "sway_speed", "max_deviation",
                      "tilt_sd", "tilt_q25", "tilt_q75",
                      "roll_min", "roll_max", "roll_mean", "roll_sd", "roll_q25", "roll_q75",
                      "pitch_min", "pitch_max", "pitch_mean", "pitch_sd", "pitch_q25", "pitch_q75",
                      "wrong_way_pressure", "wobble_count"]:
            with self.subTest(field):
                self.assertIsNotNone(getattr(result, field))

    def test_tilt_combines_roll_and_pitch_like_directions(self):
        # Roll 3 and pitch 3 is about 4.2 degrees of tilt, not 6.
        result = self.long(run(5, roll=3, pitch=3))
        self.assertAlmostEqual(result.tilt_q25, 4.24, delta=0.01)
        self.assertAlmostEqual(result.tilt_sd, 0.0)

    def test_roll_and_pitch_keep_their_side(self):
        result = self.long(run(5, roll=-2, pitch=1))
        self.assertAlmostEqual(result.roll_mean, -2.0)  # leaning left
        self.assertAlmostEqual(result.pitch_mean, 1.0)  # leaning to the front

    def test_wrong_way_pressure_and_reaction_time(self):
        # The board tipped 1 degree right; four times the weight stays right
        # (pushing it further) for 0.3 s, then moves left.
        samples = []
        for wobble in range(4):
            samples += [sample(wobble + i / 100, cop_x=20 if i < 30 else -20, roll=1) for i in range(100)]
        result = self.long(samples)
        self.assertEqual(result.wobble_count, 4)
        self.assertAlmostEqual(result.reaction_time, 0.3, delta=0.05)
        self.assertAlmostEqual(result.wrong_way_pressure, 30, delta=3)

    def test_weight_against_the_tilt_is_not_wrong_way(self):
        # The board tipped right, the weight left: correcting it.
        result = self.long(run(5, cop_x=-20, roll=1))
        self.assertEqual(result.wrong_way_pressure, 0.0)
        self.assertEqual((result.reaction_time, result.wobble_count), (None, 0))

    def test_noise_around_level_is_not_wrong_way(self):
        # Inside both dead zones: the board nearly level, the weight nearly centred.
        result = self.long(run(5, cop_x=2, roll=0.1))
        self.assertEqual(result.wrong_way_pressure, 0.0)
