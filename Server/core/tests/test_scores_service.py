import math
from unittest import mock

from django.test import SimpleTestCase

from core.models import FullStabilityResult, FullVoiceResult, PartialStabilityResult, PartialVoiceResult
from core.services import ScoresService
from core.services.ScoresService import (
    measure_level,
    pause_rhythm_bands,
    score_level,
    score_measure,
    score_result,
    signed_score,
)

# ScoresService: a measure's score from its bands (100 in good, 50 at the
# medium edge, a bell curve in between and beyond), and a result's overall
# score. With bands of their own, so the tests don't depend on the values in
# core/voice_ranges.json.

RANGES = {
    # Two-sided, per sex.
    "mean_f1": {
        "men": {"good": {"low": 500, "high": 600}, "medium": {"low": 200, "high": 800}},
        "women": {"good": {"low": 550, "high": 700}, "medium": {"low": 400, "high": 850}},
    },
    # One-sided (higher is better), with other bands for windows.
    "f0_range_q90_q10": {
        "both": {"good": {"low": 60, "high": None}, "medium": {"low": 30, "high": None}},
        "partial": {"both": {"good": {"low": 40, "high": None}, "medium": {"low": 20, "high": None}}},
    },
    # One-sided (lower is better), only on the full result.
    "mean_pause_duration": {
        "both": {"good": {"low": None, "high": 0.8}, "medium": {"low": None, "high": 1.2}},
    },
}


@mock.patch.object(ScoresService, "RANGES", RANGES)
class ScoreMeasureTests(SimpleTestCase):
    def test_two_sided(self):
        cases = [
            ("inside good", 550, 100),
            ("on the good edge", 500, 100),
            ("the medium edge, low side", 200, 50),
            ("the medium edge, high side", 800, 50),
            ("twice as far as the medium edge", 1000, 6.25),
            ("halfway to the medium edge", 350, 100 * 0.5 ** 0.25),
        ]
        for label, value, expected in cases:
            with self.subTest(label):
                self.assertAlmostEqual(score_measure("mean_f1", value, "male"), expected, places=6)

    def test_one_sided(self):
        with self.subTest("higher is better: never less than 100 above good"):
            self.assertEqual(score_measure("f0_range_q90_q10", 500), 100)
            self.assertAlmostEqual(score_measure("f0_range_q90_q10", 30), 50)
        with self.subTest("lower is better"):
            self.assertEqual(score_measure("mean_pause_duration", 0.1), 100)
            self.assertAlmostEqual(score_measure("mean_pause_duration", 1.2), 50)
            self.assertLess(score_measure("mean_pause_duration", 2.0), 50)

    def test_the_bands_for_windows(self):
        # 30 Hz: the full result's medium edge, but past the window's good one.
        self.assertAlmostEqual(score_measure("f0_range_q90_q10", 30), 50)
        self.assertEqual(score_measure("f0_range_q90_q10", 40, partial=True), 100)
        self.assertAlmostEqual(score_measure("f0_range_q90_q10", 20, partial=True), 50)

    def test_per_sex(self):
        self.assertEqual(score_measure("mean_f1", 690, "female"), 100)
        self.assertLess(score_measure("mean_f1", 690, "male"), 100)

    def test_what_cant_be_scored(self):
        cases = [
            ("no value", ("mean_f1", None, "male")),
            ("a measure without bands", ("mean_f2", 1500, "male")),
            ("bands per sex, no sex given", ("mean_f1", 550, None)),
        ]
        for label, args in cases:
            with self.subTest(label):
                self.assertIsNone(score_measure(*args))


@mock.patch.object(ScoresService, "RANGES", RANGES)
class ScoreResultTests(SimpleTestCase):
    def test_a_full_result(self):
        result = FullVoiceResult(mean_f1=550, f0_range_q90_q10=30, mean_pause_duration=0.5)
        scores = score_result(result, sex="male")
        self.assertEqual(scores["measures"], {"mean_f1": 100.0, "f0_range_q90_q10": mock.ANY,
                                              "mean_pause_duration": 100.0})
        self.assertAlmostEqual(scores["score"], (100 + 50 + 100) / 3)

    def test_a_window(self):
        # A window has no pauses; its F0 range uses the window's bands.
        result = PartialVoiceResult(mean_f1=550, f0_range_q90_q10=40)
        scores = score_result(result, sex="male")
        self.assertNotIn("mean_pause_duration", scores["measures"])
        self.assertEqual(scores["measures"]["f0_range_q90_q10"], 100)
        self.assertEqual(scores["score"], 100)

    def test_without_the_sex_only_the_shared_measures(self):
        result = FullVoiceResult(mean_f1=550, f0_range_q90_q10=60, mean_pause_duration=2.0)
        scores = score_result(result)
        self.assertIsNone(scores["measures"]["mean_f1"])
        expected_pause = 100 * math.exp(-0.5 * ((2.0 - 0.8) / (0.4 / ScoresService.SPREAD)) ** 2)
        self.assertAlmostEqual(scores["score"], (100 + expected_pause) / 2)

    def test_nothing_scored(self):
        self.assertIsNone(score_result(PartialVoiceResult(), sex="male")["score"])


class PauseRhythmBandsTests(SimpleTestCase):
    """The Pause Rhythm bands: the pause bands multiplied, whatever ranges file is configured."""

    def test_the_pause_bands_multiplied_an_open_side_stays_open(self):
        duration = {"both": {"good": {"low": 0.3, "high": 0.9}, "medium": {"low": 0.15, "high": None}}}
        frequency = {"both": {"good": {"low": 8, "high": 20}, "medium": {"low": 2, "high": 26}}}
        bands = pause_rhythm_bands(duration, frequency)["both"]
        self.assertAlmostEqual(bands["good"]["low"], 2.4)
        self.assertAlmostEqual(bands["good"]["high"], 18)
        self.assertAlmostEqual(bands["medium"]["low"], 0.3)
        self.assertIsNone(bands["medium"]["high"])

    def test_only_the_groups_both_entries_have(self):
        duration = {"men": {"good": {"low": 1, "high": 2}, "medium": {"low": 0, "high": 3}},
                    "women": {"good": {"low": 1, "high": 2}, "medium": {"low": 0, "high": 3}}}
        frequency = {"men": {"good": {"low": 5, "high": 6}, "medium": {"low": 4, "high": 7}}}
        bands = pause_rhythm_bands(duration, frequency)
        self.assertIn("men", bands)
        self.assertNotIn("women", bands)
        self.assertNotIn("both", bands)

    def test_loaded_with_the_ranges_file(self):
        self.assertIn("pause_seconds_per_minute", ScoresService.RANGES)


@mock.patch.object(ScoresService, "RANGES", RANGES)
class MeasureLevelTests(SimpleTestCase):
    """The band a value is in, from the ranges: good, medium or bad."""

    def test_two_sided(self):
        cases = [(550, "good"), (500, "good"), (450, "medium"), (800, "medium"), (850, "bad"), (100, "bad")]
        for value, level in cases:
            with self.subTest(value=value):
                self.assertEqual(measure_level("mean_f1", value, "male"), level)

    def test_one_sided_and_partial(self):
        self.assertEqual(measure_level("f0_range_q90_q10", 500), "good")
        self.assertEqual(measure_level("f0_range_q90_q10", 40), "medium")
        self.assertEqual(measure_level("f0_range_q90_q10", 40, partial=True), "good")
        self.assertEqual(measure_level("mean_pause_duration", 1.5), "bad")

    def test_what_cant_be_scored(self):
        self.assertIsNone(measure_level("mean_f1", None, "male"))
        self.assertIsNone(measure_level("mean_f1", 550))  # bands per sex, no sex
        self.assertIsNone(measure_level("mean_f2", 1500, "male"))  # no bands


@mock.patch.object(ScoresService, "SCORE_LEVELS", {"good": 75, "medium": 50})
class ScoreLevelTests(SimpleTestCase):
    # The overall stability score's level, from its own cut-offs.
    def test_the_cut_offs(self):
        self.assertEqual(score_level(100), "good")
        self.assertEqual(score_level(75), "good")
        self.assertEqual(score_level(74.9), "medium")
        self.assertEqual(score_level(50), "medium")
        self.assertEqual(score_level(49.9), "bad")
        self.assertIsNone(score_level(None))

    def test_loaded_with_the_ranges_file(self):
        self.assertEqual(set(ScoresService.SCORE_LEVELS) - {"_about"}, {"good", "medium"})


@mock.patch.object(ScoresService, "RANGES", RANGES)
class SignedScoreTests(SimpleTestCase):
    """-10 to +10 for the live graph: 0 in good, 5 at the medium edge, the sign
    for which side."""

    def test_two_sided(self):
        cases = [
            ("inside good", 550, 0),
            ("the low medium edge", 200, -5),
            ("the high medium edge", 800, 5),
            ("far below", 0, -10 * (1 - 0.5 ** ((500 / 300) ** 2))),
        ]
        for label, value, expected in cases:
            with self.subTest(label):
                self.assertAlmostEqual(signed_score("mean_f1", value, "male"), expected, places=6)

    def test_one_sided_and_partial(self):
        self.assertEqual(signed_score("f0_range_q90_q10", 500), 0)
        self.assertAlmostEqual(signed_score("f0_range_q90_q10", 30), -5)
        self.assertAlmostEqual(signed_score("f0_range_q90_q10", 20, partial=True), -5)
        self.assertAlmostEqual(signed_score("mean_pause_duration", 1.2), 5)

    def test_what_cant_be_scored(self):
        self.assertIsNone(signed_score("mean_f1", None, "male"))
        self.assertIsNone(signed_score("mean_f1", 550))


# The stability measures: the same scoring as the voice (100 in good, 50 at the
# medium edge, a bell curve in between and beyond), on the stability measures.
# With bands of their own, so the tests don't depend on the values in
# core/stability_ranges.json.

STABILITY_RANGES = {
    # Higher is better, with other bands for windows.
    "time_at_centre": {
        "both": {"good": {"low": 70, "high": None}, "medium": {"low": 40, "high": None}},
        "partial": {"both": {"good": {"low": 60, "high": None}, "medium": {"low": 30, "high": None}}},
    },
    # Lower is better.
    "sway_speed": {
        "both": {"good": {"low": None, "high": 30}, "medium": {"low": None, "high": 60}},
    },
    # Lower is better, only on the full result.
    "reaction_time": {
        "both": {"good": {"low": None, "high": 0.4}, "medium": {"low": None, "high": 0.8}},
    },
}


@mock.patch.object(ScoresService, "RANGES", STABILITY_RANGES)
class StabilityScoreMeasureTests(SimpleTestCase):
    def test_higher_is_better(self):
        self.assertEqual(score_measure("time_at_centre", 85), 100)
        self.assertEqual(score_measure("time_at_centre", 70), 100)
        self.assertAlmostEqual(score_measure("time_at_centre", 40), 50)
        self.assertLess(score_measure("time_at_centre", 20), 50)

    def test_lower_is_better(self):
        self.assertEqual(score_measure("sway_speed", 10), 100)
        self.assertAlmostEqual(score_measure("sway_speed", 60), 50)
        self.assertLess(score_measure("sway_speed", 90), 50)

    def test_window_bands(self):
        self.assertEqual(score_measure("time_at_centre", 60, partial=True), 100)
        self.assertAlmostEqual(score_measure("time_at_centre", 30, partial=True), 50)
        # No window bands of its own: the usual ones.
        self.assertAlmostEqual(score_measure("sway_speed", 60, partial=True), 50)

    def test_not_scored(self):
        self.assertIsNone(score_measure("sway_speed", None))
        self.assertIsNone(score_measure("roll_min", -2.0))  # no bands


@mock.patch.object(ScoresService, "RANGES", STABILITY_RANGES)
class StabilityScoreResultTests(SimpleTestCase):
    def test_a_full_result(self):
        result = FullStabilityResult(time_at_centre=80, sway_speed=60, reaction_time=0.3, roll_min=-2.0)
        scores = score_result(result)
        self.assertEqual(set(scores["measures"]), {"time_at_centre", "sway_speed", "reaction_time"})
        self.assertAlmostEqual(scores["score"], (100 + 50 + 100) / 3)

    def test_a_window(self):
        # A window has no reaction time; its time at centre uses the window's bands.
        result = PartialStabilityResult(time_at_centre=60, sway_speed=20)
        scores = score_result(result)
        self.assertNotIn("reaction_time", scores["measures"])
        self.assertEqual(scores["score"], 100)

    def test_nothing_scored(self):
        self.assertIsNone(score_result(PartialStabilityResult())["score"])


@mock.patch.object(ScoresService, "RANGES", STABILITY_RANGES)
class StabilityMeasureLevelTests(SimpleTestCase):
    def test_levels(self):
        self.assertEqual(measure_level("sway_speed", 30), "good")
        self.assertEqual(measure_level("sway_speed", 45), "medium")
        self.assertEqual(measure_level("sway_speed", 61), "bad")
        self.assertEqual(measure_level("time_at_centre", 35, partial=True), "medium")
        self.assertIsNone(measure_level("sway_speed", None))
