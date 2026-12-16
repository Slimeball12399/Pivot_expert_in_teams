from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from accounts.models import SpeakerProfile
from accounts.tests.utils import make_speaker, make_trainer
from core.models import (
    FullStabilityResult,
    FullVoiceResult,
    PartialStabilityResult,
    PartialVoiceResult,
    Session,
    Talk,
)
from core.services.GraphsService import USUAL_RANGE, get_talk_graphs
from core.services.ScoresService import measure_level, score_measure
from core.services.TalksService import get_talk

# get_talk_graphs(): a talk's graph config and its metadata. The session page
# and the JSON endpoint using it are tested with the web views.


class GetTalkGraphsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.trainer = make_trainer("anne@example.com")
        cls.speaker = make_speaker("mikkel@example.com", cls.trainer).speaker_profile
        cls.now = timezone.now()
        cls.session = Session.objects.create(
            trainer=cls.trainer, speaker=cls.speaker, status=Session.Status.FINISHED,
            started_at=cls.now - timedelta(hours=1), ended_at=cls.now - timedelta(minutes=30))

    def make_talk(self, minutes_ago, seconds, score=None, windows=(), status=Talk.Status.COMPLETED):
        """A talk of `seconds` recorded seconds; with `score`, a full voice
        result; `windows` are (seconds in, window score) partial results."""
        talk = Talk.objects.create(
            session=self.session, status=status,
            started_at=self.now - timedelta(minutes=minutes_ago), duration=timedelta(seconds=seconds))
        if score is not None:
            FullVoiceResult.objects.create(talk=talk, voice_score=score)
        for second, window_score in windows:
            PartialVoiceResult.objects.create(
                talk=talk, start_at=talk.started_at + timedelta(seconds=second),
                window_length=timedelta(seconds=30), voice_score=window_score)
        return talk

    def graphs(self, talk):
        return get_talk_graphs(get_talk(user=self.trainer.user, talk_id=talk.id))

    def test_graphs_and_metadata(self):
        self.make_talk(58, 60, score=50)
        self.make_talk(56, 60, status=Talk.Status.DISCARDED)  # counted: talks keep their numbers
        talk = self.make_talk(50, 400, score=72.6, windows=[(5, 67.5), (0, 40.0)])
        talk.pauses.create(paused_at=talk.started_at + timedelta(seconds=100),
                           resumed_at=talk.started_at + timedelta(seconds=120))
        graphs = self.graphs(talk)

        with self.subTest("metadata: the third talk (the discarded one counts), its start and real length"):
            self.assertEqual(graphs["talk"], {
                "id": talk.id, "number": 3, "started_at": talk.started_at, "length": 420,
                "board_mode": "passive", "difficulty": 1})
        with self.subTest("each window's score at its end, in time order, on 0 to 100; a gap at the pause"):
            # 30 s windows starting at 0 and 5 s: their points at 30 and 35 s; the pause at 100 s.
            self.assertEqual(graphs["voice_config"]["points"], [[30.0, 40.0], [35.0, 67.5], [100.0, None]])
            self.assertEqual(graphs["voice_config"]["y"], {"min": 0, "max": 100, "interval": 20})
            self.assertEqual(graphs["voice_config"]["target"], USUAL_RANGE)
        with self.subTest("the axis: the real length, pauses included, a minute at a time"):
            self.assertEqual(graphs["voice_config"]["x"],
                             {"min": 0, "max": 420, "interval": 10, "window": 60})
            self.assertEqual(graphs["stability_config"]["x"], graphs["voice_config"]["x"])
        with self.subTest("the speech score, rounded; no stability yet"):
            self.assertEqual(graphs["speech_score"], 73)
            self.assertIsNone(graphs["stability_score"])
            self.assertEqual(graphs["stability_config"]["points"], [[100.0, None]])  # only the pause's gap
        with self.subTest("its stability score, rounded, once the stability job saved it"):
            FullStabilityResult.objects.create(talk=talk, stability_score=64.4)
            self.assertEqual(self.graphs(talk)["stability_score"], 64)

    def test_marker_dots_where_the_line_leaves_the_usual_range(self):
        # On 0 to 100: 50 is the band's lower edge (inside), 45 and 10 below it.
        # 30 s windows, so each point is 30 s after its window's start.
        talk = self.make_talk(50, 120, score=60,
                              windows=[(0, 70.0), (5, 50.0), (10, 45.0), (15, 100.0), (20, 10.0)])
        self.assertEqual(self.graphs(talk)["voice_config"]["markers"], [[40.0, 45.0], [50.0, 10.0]])

    def test_the_four_voice_tiles(self):
        talk = self.make_talk(50, 120)
        FullVoiceResult.objects.create(talk=talk, voice_score=70, f0_range_q90_q10=60, spl_dbfs=-20,
                                       mean_pause_duration=0.6, pause_frequency=12, mean_speaking_rate=4.5)
        tiles = self.graphs(talk)["voice_tiles"]
        self.assertEqual([tile["key"] for tile in tiles], ["pitch_range", "loudness", "pause_rhythm", "pace"])
        with self.subTest("the measured values; pause rhythm: 0.6 s x 12 a minute"):
            self.assertEqual([tile["value"] for tile in tiles], [60.0, -20.0, 7.2, 4.5])
            self.assertEqual([tile["unit"] for tile in tiles], ["Hz", "dB", "s/min", "syl/s"])
        measures = ["f0_range_q90_q10", "spl_dbfs", "pause_seconds_per_minute", "mean_speaking_rate"]
        for tile, measure in zip(tiles, measures):
            with self.subTest(f"{tile['key']}: its score and band from the ranges file"):
                self.assertEqual(tile["score"], round(score_measure(measure, tile["value"], talk.session.speaker.sex)))
                self.assertEqual(tile["level"], measure_level(measure, tile["value"], talk.session.speaker.sex))

    def test_the_four_stability_tiles(self):
        talk = self.make_talk(50, 120)
        FullStabilityResult.objects.create(talk=talk, stability_score=64.4, sway_deviation=12.3, sway_speed=9.8,
                                           time_at_centre=71.0, max_deviation=33.3)
        tiles = self.graphs(talk)["stability_tiles"]
        self.assertEqual([tile["key"] for tile in tiles],
                         ["sway_deviation", "sway_speed", "time_at_centre", "max_deviation"])
        self.assertEqual([tile["value"] for tile in tiles], [12.3, 9.8, 71.0, 33.3])
        self.assertEqual([tile["unit"] for tile in tiles], ["mm", "mm/s", "%", "mm"])
        for tile in tiles[:3]:
            with self.subTest(f"{tile['key']}: its score and band from the ranges file"):
                self.assertEqual(tile["score"], round(score_measure(tile["key"], tile["value"])))
                self.assertEqual(tile["level"], measure_level(tile["key"], tile["value"]))
        with self.subTest("max deviation is shown, not scored"):
            self.assertEqual((tiles[3]["score"], tiles[3]["level"]), (None, None))

    def test_no_full_stability_result_no_stability_tile_values(self):
        tiles = self.graphs(self.make_talk(50, 90))["stability_tiles"]
        self.assertEqual([(tile["value"], tile["score"], tile["level"]) for tile in tiles], [(None, None, None)] * 4)

    def test_the_tiles_use_the_speakers_sex(self):
        talk = self.make_talk(50, 120)
        FullVoiceResult.objects.create(talk=talk, f0_range_q90_q10=60)
        for sex in ("male", "female"):
            with self.subTest(sex=sex):
                SpeakerProfile.objects.filter(pk=self.speaker.pk).update(sex=sex)
                tile = self.graphs(talk)["voice_tiles"][0]
                self.assertEqual(tile["score"], round(score_measure("f0_range_q90_q10", 60, sex)))
                self.assertEqual(tile["level"], measure_level("f0_range_q90_q10", 60, sex))

    def test_no_full_result_no_tile_values(self):
        tiles = self.graphs(self.make_talk(50, 90))["voice_tiles"]
        self.assertEqual([(tile["value"], tile["score"], tile["level"]) for tile in tiles], [(None, None, None)] * 4)

    def test_a_pause_breaks_the_line(self):
        # Windows ending at 30 and 35 s, a pause from 40 to 50 s, one ending at 80 s after it.
        talk = self.make_talk(50, 120, score=60, windows=[(0, 70.0), (5, 60.0), (50, 65.0)])
        talk.pauses.create(paused_at=talk.started_at + timedelta(seconds=40),
                           resumed_at=talk.started_at + timedelta(seconds=50))
        graphs = self.graphs(talk)
        self.assertEqual(graphs["voice_config"]["points"],
                         [[30.0, 70.0], [35.0, 60.0], [40.0, None], [80.0, 65.0]])
        self.assertEqual(graphs["voice_config"]["markers"], [])  # the gap is no marker

    def test_the_stability_windows_at_their_ends_with_the_pause_gap(self):
        # 5 s windows from 0, 5 and (after a pause from 12 to 20 s) 20 s; 40 is below the band.
        talk = self.make_talk(50, 120, score=60)
        for second, window_score in [(20, 40.0), (0, 80.0), (5, 70.0)]:
            PartialStabilityResult.objects.create(
                talk=talk, start_at=talk.started_at + timedelta(seconds=second),
                window_length=timedelta(seconds=5), stability_score=window_score)
        PartialStabilityResult.objects.create(  # one the window couldn't score: no point
            talk=talk, start_at=talk.started_at + timedelta(seconds=30), window_length=timedelta(seconds=5))
        talk.pauses.create(paused_at=talk.started_at + timedelta(seconds=12),
                           resumed_at=talk.started_at + timedelta(seconds=20))
        config = self.graphs(talk)["stability_config"]
        self.assertEqual(config["points"], [[5.0, 80.0], [10.0, 70.0], [12.0, None], [25.0, 40.0]])
        self.assertEqual(config["markers"], [[25.0, 40.0]])
        self.assertEqual(config["y"], {"min": 0, "max": 100, "interval": 20})
        self.assertEqual(config["target"], USUAL_RANGE)
        with self.subTest("the voice line has the same gap, and no stability point"):
            self.assertEqual(self.graphs(talk)["voice_config"]["points"], [[12.0, None]])

    def test_the_first_short_window_is_at_its_end(self):
        talk = self.make_talk(50, 120, score=60)
        PartialVoiceResult.objects.create(talk=talk, start_at=talk.started_at,
                                          window_length=timedelta(seconds=10), voice_score=70.0)
        self.assertEqual(self.graphs(talk)["voice_config"]["points"], [[10.0, 70.0]])

    def test_a_talk_without_results(self):
        graphs = self.graphs(self.make_talk(50, 90))
        self.assertEqual(graphs["voice_config"]["points"], [])
        self.assertIsNone(graphs["speech_score"])
        self.assertEqual(graphs["voice_config"]["x"]["max"], 90)

    def test_no_talk(self):
        graphs = get_talk_graphs(None)
        self.assertIsNone(graphs["talk"])
        self.assertEqual(graphs["voice_config"]["points"], [])
        self.assertEqual(graphs["voice_config"]["x"], {"min": 0, "max": 60, "interval": 10, "window": 60})
        self.assertIsNone(graphs["speech_score"])
