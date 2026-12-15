import math
import shutil
import struct
import sys
import tempfile
import uuid
import wave
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.test import SimpleTestCase

from core.models import FullVoiceResult, PartialVoiceResult, Talk
from core.services.VoiceAnalysis import VoiceAnalysis, VoiceAnalysisError, VoiceRunner, combine_chunks

# VoiceAnalysis: running the tool in its own process, reading its output into
# the result models, and that every failure raises VoiceAnalysisError instead
# of failing silently. Small fake tools stand in for the extractor, so the
# numbers are known; one test runs the real mock when it is there.
# No database: the results are returned unsaved.

# What the fake "good" tool reports, in the tool's own keys.
GOOD_OUTPUT = {
    "meanF0": 120, "F0q10": 100, "F0q90": 150, "meanF1": 500, "meanF2": 1500, "meanF3": 2500,
    "H1-H2": 4, "H1-A3": 20, "meanSpeakingRate": 5, "meanPauseDuration": 0.5,
    "pauseCount": 6, "RMSmean": 0.1,
}
AUDIO_SECONDS = 30
# The mock extractor next to Server/ (the default VOICE_ANALYSIS_SCRIPT).
MOCK_TOOL = Path(settings.BASE_DIR) / ".." / "VoiceMock" / "FeatureExtractor.py"

# Fake tools: ProcessSingleFile(path, log_name, setup) like the real one, run
# as a program (MAIN, appended to each) the way the server runs them.
MAIN = (
    "\nimport sys\n"
    "if __name__ == '__main__':\n"
    "    ProcessSingleFile(sys.argv[1], 'featureExtractor.log', 'FE_Setup.json')\n"
)
WRITE_OUTPUT = (
    "def write(path, keys, values):\n"
    "    with open(path + '.txt', 'w', encoding='utf-8', newline='') as f:\n"
    "        f.write('features:\\t' + '\\t'.join(keys) + '\\r\\n' + 'values:\\t' + '\\t'.join(values))\n"
)
TOOLS = {
    "Good": WRITE_OUTPUT + (
        f"OUTPUT = {GOOD_OUTPUT!r}\n"
        "def ProcessSingleFile(path, log_name, setup):\n"
        "    write(path, list(OUTPUT), [str(v) for v in OUTPUT.values()])\n"
        "    return True\n"),
    "Silent": WRITE_OUTPUT + (
        f"OUTPUT = {dict(GOOD_OUTPUT, RMSmean=0)!r}\n"
        "def ProcessSingleFile(path, log_name, setup):\n"
        "    write(path, list(OUTPUT), [str(v) for v in OUTPUT.values()])\n"
        "    return True\n"),
    "Skips": "def ProcessSingleFile(path, log_name, setup):\n    print('skipped'); return None\n",
    "Crashes": "def ProcessSingleFile(path, log_name, setup):\n    raise RuntimeError('tool exploded')\n",
    "WritesNothing": "def ProcessSingleFile(path, log_name, setup):\n    return True\n",
    "WritesAWord": WRITE_OUTPUT + (
        "def ProcessSingleFile(path, log_name, setup):\n"
        "    write(path, ['meanF0'], ['abc']); return True\n"),
    "WritesNan": WRITE_OUTPUT + (
        "def ProcessSingleFile(path, log_name, setup):\n"
        "    write(path, ['meanF0'], ['nan']); return True\n"),
    "Uneven": WRITE_OUTPUT + (
        "def ProcessSingleFile(path, log_name, setup):\n"
        "    write(path, ['meanF0', 'meanF1'], ['120']); return True\n"),
    "LeavesOutKeys": WRITE_OUTPUT + (
        "def ProcessSingleFile(path, log_name, setup):\n"
        "    write(path, ['meanF0'], ['120']); return True\n"),
    "Hangs": "import time\ndef ProcessSingleFile(path, log_name, setup):\n    time.sleep(30)\n",
    # Reports the sex it was given (VOICE_SEX) as its mean F0.
    "ReadsSex": "import os\n" + WRITE_OUTPUT + (
        f"OUTPUT = {GOOD_OUTPUT!r}\n"
        "def ProcessSingleFile(path, log_name, setup):\n"
        "    OUTPUT['meanF0'] = {'male': 120, 'female': 210}.get(os.environ.get('VOICE_SEX'), 0)\n"
        "    write(path, list(OUTPUT), [str(v) for v in OUTPUT.values()])\n"
        "    return True\n"),
    # Reads its setup by a relative path, like the real one: only works from its own folder.
    "NeedsSetup": WRITE_OUTPUT + (
        f"OUTPUT = {GOOD_OUTPUT!r}\n"
        "def ProcessSingleFile(path, log_name, setup):\n"
        "    open(setup, encoding='utf-8').read()\n"
        "    write(path, list(OUTPUT), [str(v) for v in OUTPUT.values()])\n"
        "    return True\n"),
}


class VoiceAnalysisTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.folder = Path(tempfile.mkdtemp())
        for name, code in TOOLS.items():
            (cls.folder / f"{name}.py").write_text(code + MAIN, encoding="utf-8")
        (cls.folder / "FE_Setup.json").write_text("{}", encoding="utf-8")

        cls.audio = cls.folder / "talk.wav"
        with wave.open(str(cls.audio), "wb") as audio:  # 30 s of a quiet tone
            audio.setnchannels(1)
            audio.setsampwidth(2)
            audio.setframerate(1000)
            audio.writeframes(b"".join(
                struct.pack("<h", int(3000 * math.sin(i / 5))) for i in range(1000 * AUDIO_SECONDS)))
        cls.not_audio = cls.folder / "notes.txt"
        cls.not_audio.write_text("not a recording", encoding="utf-8")

        cls.talk = Talk(id=uuid.uuid4())
        cls.start_at = datetime(2026, 11, 16, 17, 0, tzinfo=timezone.utc)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)
        super().tearDownClass()

    def analysis(self, tool="Good", **kwargs):
        """A VoiceAnalysis running one of the fake tools with this Python."""
        return VoiceAnalysis(**{"script": self.folder / f"{tool}.py", "python": sys.executable, **kwargs})

    def runner(self, tool="Good", sex=None):
        """A VoiceRunner keeping one of the fake tools loaded, with this Python; closed after the test."""
        runner = VoiceRunner(script=self.folder / f"{tool}.py", python=sys.executable, sex=sex)
        self.addCleanup(runner.close)
        return runner

    def assertFails(self, expected, func, *args):
        """func(*args) raises VoiceAnalysisError, with `expected` in its message."""
        with self.assertRaises(VoiceAnalysisError) as ctx:
            func(*args)
        self.assertIn(expected, str(ctx.exception))
        return ctx.exception

    def test_short_analysis(self):
        result = self.analysis().get_short_analysis(self.audio, self.talk, self.start_at)

        self.assertIsInstance(result, PartialVoiceResult)
        self.assertEqual(result.talk, self.talk)
        self.assertEqual(result.start_at, self.start_at)
        self.assertEqual(result.window_length, timedelta(seconds=AUDIO_SECONDS))
        expected = {
            "mean_f0": 120, "f0_range_q90_q10": 50, "mean_f1": 500, "mean_f2": 1500,
            "mean_f3": 2500, "h1_h2_corrected": 4, "h1_a3_corrected": 20, "mean_speaking_rate": 5,
        }
        for field, value in expected.items():
            with self.subTest(field):
                self.assertEqual(getattr(result, field), value)
        with self.subTest("left for later: the score, and voiced seconds the tool doesn't give"):
            self.assertIsNone(result.voice_score)
            self.assertIsNone(result.voiced_seconds)

    def test_the_speakers_sex_goes_to_the_tool(self):
        """In VOICE_SEX, for the short and the long analysis; none without a sex."""
        for sex, mean_f0 in (("female", 210), ("male", 120), (None, 0)):
            with self.subTest(sex=sex):
                short = self.analysis("ReadsSex").get_short_analysis(self.audio, self.talk, self.start_at, sex)
                self.assertEqual(short.mean_f0, mean_f0)
                long = self.analysis("ReadsSex").get_long_analysis(self.audio, self.talk, sex)
                self.assertEqual(long.mean_f0, mean_f0)

    def test_long_analysis(self):
        result = self.analysis().get_long_analysis(self.audio, self.talk)

        self.assertIsInstance(result, FullVoiceResult)
        self.assertEqual(result.talk, self.talk)
        cases = [
            ("a shared measure", "f0_range_q90_q10", 50),
            ("speaking rate", "mean_speaking_rate", 5),
            ("mean pause", "mean_pause_duration", 0.5),
            ("pauses per minute: 6 in 30 s", "pause_frequency", 12),
            ("loudness: 20 * log10(0.1)", "spl_dbfs", -20),
        ]
        for label, field, value in cases:
            with self.subTest(label):
                self.assertAlmostEqual(getattr(result, field), value)
        self.assertIsNone(result.voice_score)

    def test_runs_from_its_own_folder_so_its_setup_is_found(self):
        result = self.analysis("NeedsSetup").get_short_analysis(self.audio, self.talk, self.start_at)
        self.assertEqual(result.mean_f0, 120)

    def test_output_never_lands_next_to_the_audio(self):
        self.analysis().get_long_analysis(self.audio, self.talk)
        self.assertFalse(Path(f"{self.audio}.txt").exists())

    def test_failures_raise(self):
        missing_audio = self.folder / "missing.wav"
        cases = [
            ("the audio file is missing", "Good", {}, missing_audio, "audio file isn't there"),
            ("the tool is missing", "NoSuchTool", {}, self.audio, "tool isn't there"),
            ("the tool skips the file", "Skips", {}, self.audio, "skipped"),
            ("the tool crashes", "Crashes", {}, self.audio, "failed (exit code 1)"),
            ("the tool writes nothing", "WritesNothing", {}, self.audio, "wrote no output"),
            ("the tool writes a word", "WritesAWord", {}, self.audio, "not a number"),
            ("the tool writes nan", "WritesNan", {}, self.audio, "meanF0 is nan"),
            ("features and values don't match", "Uneven", {}, self.audio, "2 features but 1 values"),
            ("the tool leaves out keys", "LeavesOutKeys", {}, self.audio, "is missing: F0q10"),
            ("the tool hangs", "Hangs", {"timeout": 1}, self.audio, "took longer than 1 s"),
            ("the Python can't start", "Good", {"python": str(self.folder / "no-python")},
             self.audio, "Can't start"),
        ]
        for label, tool, options, audio, expected in cases:
            with self.subTest(label):
                self.assertFails(expected, self.analysis(tool, **options).get_short_analysis,
                                 audio, self.talk, self.start_at)

        with self.subTest("a crash brings the tool's own error along"):
            error = self.assertFails("tool exploded", self.analysis("Crashes").get_long_analysis,
                                     self.audio, self.talk)
            self.assertIn("RuntimeError", str(error))

    def test_long_analysis_failures_raise(self):
        cases = [
            ("not a WAV", "Good", self.not_audio, "Can't read the length"),
            ("silent audio has no loudness", "Silent", self.audio, "is silent"),
        ]
        for label, tool, audio, expected in cases:
            with self.subTest(label):
                self.assertFails(expected, self.analysis(tool).get_long_analysis, audio, self.talk)

    @skipUnless(MOCK_TOOL.is_file(), "the mock voice analysis tool isn't there")
    def test_the_mock_tool(self):
        """The mock (VoiceMock/FeatureExtractor.py) end to end, run like the real
        extractor. Not the tool from settings: the real one may reject this
        synthetic tone, which says nothing about the server."""
        result = VoiceAnalysis(script=MOCK_TOOL, python=sys.executable).get_long_analysis(self.audio, self.talk)
        for field in ("mean_f0", "f0_range_q90_q10", "mean_speaking_rate", "pause_frequency", "spl_dbfs"):
            with self.subTest(field):
                self.assertTrue(math.isfinite(getattr(result, field)))

    def test_the_runner_keeps_the_tool_loaded(self):
        """A live session's runner: every window in the same process, with the same results as a run of its own."""
        runner = self.runner()
        analysis = self.analysis(runner=runner)
        first = analysis.get_short_analysis(self.audio, self.talk, self.start_at)
        process = runner.process
        second = analysis.get_short_analysis(self.audio, self.talk, self.start_at)
        self.assertIs(runner.process, process)
        self.assertIsNone(process.poll())
        for result in (first, second):
            self.assertEqual((result.mean_f0, result.f0_range_q90_q10, result.mean_speaking_rate), (120, 50, 5))

    def test_the_runner_can_start_before_the_first_window(self):
        runner = self.runner()
        process = runner.start()
        self.assertIs(runner.start(), process)  # already running: the same one
        self.analysis(runner=runner).get_short_analysis(self.audio, self.talk, self.start_at)
        self.assertIs(runner.process, process)

    def test_the_runner_gives_the_tool_the_speakers_sex(self):
        """In VOICE_SEX when its process starts (the tool may read it once, on import)."""
        for sex, mean_f0 in (("female", 210), ("male", 120), (None, 0)):
            with self.subTest(sex=sex):
                result = self.analysis(runner=self.runner("ReadsSex", sex=sex)).get_short_analysis(
                    self.audio, self.talk, self.start_at)
                self.assertEqual(result.mean_f0, mean_f0)

    def test_the_runner_runs_from_the_tools_folder(self):
        result = self.analysis(runner=self.runner("NeedsSetup")).get_short_analysis(
            self.audio, self.talk, self.start_at)
        self.assertEqual(result.mean_f0, 120)

    def test_runner_failures_raise(self):
        cases = [
            ("the tool raises (the runner goes on)", "Crashes", "tool exploded"),
            ("the tool skips the file", "Skips", "wrote no output"),
            ("output without the needed keys", "LeavesOutKeys", "is missing"),
        ]
        for label, tool, expected in cases:
            with self.subTest(label):
                runner = self.runner(tool)
                self.assertFails(expected, self.analysis(runner=runner).get_short_analysis,
                                 self.audio, self.talk, self.start_at)
                if tool == "Crashes":
                    self.assertIsNone(runner.process.poll())

    def test_a_hanging_tool_is_stopped_and_the_next_window_starts_a_new_runner(self):
        runner = self.runner("Hangs")
        analysis = self.analysis(runner=runner, timeout=1)
        self.assertFails("took longer than 1 s", analysis.get_short_analysis, self.audio, self.talk, self.start_at)
        self.assertIsNone(runner.process)

    def test_a_closed_runner_doesnt_start_again(self):
        runner = self.runner()
        analysis = self.analysis(runner=runner)
        analysis.get_short_analysis(self.audio, self.talk, self.start_at)
        process = runner.process
        runner.close()
        self.assertIsNotNone(process.poll())
        self.assertFails("is closed", analysis.get_short_analysis, self.audio, self.talk, self.start_at)
        self.assertIsNone(runner.process)


class CombineChunksTests(SimpleTestCase):
    """combine_chunks: a live window from its analysed chunks."""

    start = datetime(2026, 12, 12, 14, 0, tzinfo=timezone.utc)

    def chunk(self, second, seconds=5, **measures):
        return PartialVoiceResult(talk=Talk(id=uuid.uuid4()), start_at=self.start + timedelta(seconds=second),
                                  window_length=timedelta(seconds=seconds), **measures)

    def test_the_window_spans_its_chunks(self):
        window = combine_chunks([self.chunk(0, mean_f0=100.0), self.chunk(5, seconds=10, mean_f0=130.0)])
        self.assertEqual((window.start_at, window.window_length), (self.start, timedelta(seconds=15)))
        self.assertEqual(window.mean_f0, 120.0)  # weighted by length: (100*5 + 130*10) / 15

    def test_speaking_rate_is_syllables_over_the_whole_time(self):
        window = combine_chunks([
            self.chunk(0, mean_f0=100.0, mean_speaking_rate=4.0),
            self.chunk(5, mean_f0=110.0, mean_speaking_rate=6.0),
            self.chunk(10),  # the tool couldn't analyse it
        ])
        self.assertEqual(window.mean_speaking_rate, 50 / 15)  # 20 + 30 syllables in 15 s
        self.assertEqual(window.mean_f0, 105.0)  # only the analysed chunks

    def test_f0_range_is_the_mean_q90_minus_the_mean_q10(self):
        window = combine_chunks([self.chunk(0, f0_range_q90_q10=40.0), self.chunk(5, f0_range_q90_q10=60.0)])
        self.assertEqual(window.f0_range_q90_q10, 50.0)

    def test_no_analysed_chunk_no_window(self):
        self.assertIsNone(combine_chunks([self.chunk(0), self.chunk(5)]))
