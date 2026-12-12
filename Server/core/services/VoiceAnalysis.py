"""Runs the voice analysis tool (VoiceMock/FeatureExtractor.py for now, the
real extractor later) and turns its output into the voice result models in
core/models/results.py (PartialVoiceResult, FullVoiceResult).

How the tool is run: as a normal program, the same as by hand,

    cd <the tool's folder>
    <VOICE_ANALYSIS_PYTHON> <VOICE_ANALYSIS_SCRIPT> <file.wav>

so its own __main__ runs: its logging and its setup (FE_Setup.json,
featureExtractor.log), which it finds relative to its folder, the working
directory. The WAV is a copy in a temporary folder of our own.
The speaker's sex goes in the environment variable VOICE_SEX ("male" or
"female"), so the command stays the same as by hand.
- output: a text file next to the input, named `<file.wav>.txt`, with two
  tab-separated lines:
      features:<TAB>minF0<TAB>maxF0<TAB>...
      values:<TAB>81.2<TAB>243.7<TAB>...
- a file it skips (missing or empty) gets no output; what it printed goes
  into the error.

The tool runs in its own process, so a crash or a hang in it can't take the
server down, and its error output ends up in the raised error. Every
failure raises VoiceAnalysisError; nothing fails silently.

The live windows (FeedbackService) don't start the tool for every window:
each live session keeps it loaded in a process of its own (VoiceRunner,
running voice_runner.py), so the tool's Python and its imports start once
per session instead of every 5 seconds. Its output is the same <file.wav>.txt.
"""
import json
import math
import os
import shutil
import subprocess
import tempfile
import threading
import wave
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings

from core.models import FullVoiceResult, PartialVoiceResult, Talk

# Tool output keys each analysis needs.
SHORT_KEYS = ("meanF0", "F0q10", "F0q90", "meanF1", "meanF2", "meanF3", "H1-H2", "H1-A3",
              "meanSpeakingRate")
LONG_KEYS = SHORT_KEYS + ("meanPauseDuration", "pauseCount", "RMSmean")

# How much of the tool's error output (or what it printed) goes into the error message.
STDERR_TAIL = 2000
# The script VoiceRunner keeps the tool loaded with, next to this file.
RUNNER_SCRIPT = Path(__file__).with_name("voice_runner.py")
# A window's measures (PartialVoiceResult): the fields combine_chunks combines.
WINDOW_MEASURES = ("mean_f0", "f0_range_q90_q10", "mean_f1", "mean_f2", "mean_f3",
                   "h1_h2_corrected", "h1_a3_corrected", "mean_speaking_rate")


class VoiceAnalysisError(Exception):
    """The voice analysis couldn't produce results. The message says why."""


def combine_chunks(chunks: list[PartialVoiceResult]) -> PartialVoiceResult | None:
    """One live window from its analysed chunks (oldest first, each an
    unsaved PartialVoiceResult of a few seconds), as an unsaved
    PartialVoiceResult, so the tool only analyses the newest few seconds at
    every mark instead of the whole window again. A chunk the tool couldn't
    analyse has no measures, only start_at and window_length.

    - start_at: the first chunk's; window_length: all chunks together.
    - Speaking rate: syllables over time (pauses included), so every chunk's
      length counts, and a chunk without measures counts as time without
      syllables. The same as one run over the whole window, but for a
      syllable cut by a chunk's edge.
    - The other measures: the mean of the analysed chunks', weighted by their
      length. Close to one run over the whole window; exact would need each
      chunk's voiced time, which the tool doesn't report. The F0 range comes
      out as the weighted mean Q90 minus the weighted mean Q10: an estimate
      (percentiles don't combine exactly) that misses pitch moving between
      chunks, so it reads a bit narrower than one run over the whole window.

    Each measure comes from the chunks that have it. None when no chunk has
    any measure."""
    window_length = sum((chunk.window_length for chunk in chunks), timedelta())
    measures = {}
    for field in WINDOW_MEASURES:
        values = [(getattr(chunk, field), chunk.window_length.total_seconds())
                  for chunk in chunks if getattr(chunk, field) is not None]
        if not values:
            measures[field] = None
            continue
        # Speaking rate over the whole window; the other measures over the chunks that have them.
        seconds = (window_length.total_seconds() if field == "mean_speaking_rate"
                   else sum(length for _, length in values))
        measures[field] = sum(value * length for value, length in values) / seconds
    if all(value is None for value in measures.values()):
        return None
    return PartialVoiceResult(talk=chunks[0].talk, start_at=chunks[0].start_at,
                              window_length=window_length, **measures)


class VoiceRunner:
    """The tool kept loaded in a process of its own (voice_runner.py) for
    one live session's chunks. The process starts early (start, with the
    session's first frame) or else with the first chunk (run), and ends when
    the session finishes (close). One that crashed or was stopped for taking
    too long starts again with the next chunk. One chunk at a time:
    FeedbackService runs at most one per session. What the tool prints goes
    to the live process's own stderr (its log)."""

    def __init__(self, script: str | None = None, python: str | None = None,
                 sex: str | None = None) -> None:
        """`script` and `python` as for VoiceAnalysis (default: settings);
        `sex`: the session's speaker's, for the tool."""
        self.script = Path(script or settings.VOICE_ANALYSIS_SCRIPT)
        self.python = python or settings.VOICE_ANALYSIS_PYTHON
        # The speaker's sex, in VOICE_SEX when the process starts: the tool
        # may read it once, when it is imported, so it can't change per chunk.
        # A session has one speaker; set it before the process starts.
        self.sex = sex
        self.process: subprocess.Popen | None = None
        # Closed (the session finished): never starts again.
        self.closed = False
        # start() runs from two threads (the early start and the first chunk): one process only.
        self.lock = threading.Lock()

    def start(self) -> subprocess.Popen:
        """Starts the process unless it is running, and returns it. The tool
        then loads in the background, so the first chunk doesn't wait for it.
        Raises VoiceAnalysisError when the runner is closed or can't start."""
        with self.lock:
            if self.closed:
                raise VoiceAnalysisError("The session's voice analysis runner is closed.")
            if self.process is not None and self.process.poll() is None:
                return self.process
            try:
                self.process = subprocess.Popen(
                    [self.python, str(RUNNER_SCRIPT), str(self.script)],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8",
                    cwd=self.script.parent, env=dict(os.environ, VOICE_SEX=self.sex) if self.sex else None)
            except OSError as exc:
                raise VoiceAnalysisError(f"Can't start {self.python}: {exc}") from exc
            return self.process

    def run(self, wav_path: Path, timeout: float):
        """Runs the tool on `wav_path`, which then has its output next to it
        (<wav_path>.txt), or nothing if the tool skipped it. Raises
        VoiceAnalysisError when the runner is closed, can't start, the tool
        raises, or it takes longer than `timeout` seconds (then it is stopped,
        and the next window starts a new one)."""
        process = self.start()
        # Taking too long: killed, which ends the read below.
        timer = threading.Timer(timeout, process.kill)
        timer.start()
        try:
            process.stdin.write(f"{wav_path}\n")
            process.stdin.flush()
            line = process.stdout.readline()
        except (OSError, ValueError):
            # It died, or close() closed it meanwhile.
            line = ""
        finally:
            timer.cancel()
        if not line:
            if self.process is process:
                self.process = None
            process.kill()
            raise VoiceAnalysisError(
                f"The voice analysis runner stopped on {wav_path.name}: it took longer than {timeout} s, "
                "crashed, or couldn't load the tool (its error is in the live process's log).")
        answer = json.loads(line)
        if not answer["ok"]:
            raise VoiceAnalysisError(f"The voice analysis of {wav_path.name} failed:\n{answer['error']}")

    def close(self):
        """Ends the runner for good: closing its stdin ends it; killed if it
        hasn't ended within 5 s (a window still running)."""
        self.closed = True
        process, self.process = self.process, None
        if process is None:
            return
        try:
            process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        process.stdout.close()


class VoiceAnalysis:
    def __init__(self, script: str | None = None, python: str | None = None,
                 timeout: int = 300, runner: VoiceRunner | None = None) -> None:
        """`script`: the tool's .py file; `python`: the Python that runs it
        (default: settings.VOICE_ANALYSIS_SCRIPT and VOICE_ANALYSIS_PYTHON);
        `timeout`: seconds before a run is stopped and counts as failed;
        `runner`: a live session's VoiceRunner to run the tool in, instead of
        a new process for this run."""
        self.script = Path(script or settings.VOICE_ANALYSIS_SCRIPT)
        self.python = python or settings.VOICE_ANALYSIS_PYTHON
        self.timeout = timeout
        self.runner = runner

    def get_short_analysis(self, wav_path: str | Path, talk: Talk,
                           start_at: datetime, sex: str | None = None) -> PartialVoiceResult:
        """One window of `talk` that starts at `start_at` (UTC), as an unsaved
        PartialVoiceResult; the caller saves it. `sex`: the speaker's, for the tool. window_length is the length
        of the WAV. voiced_seconds stays empty: the tool doesn't report it."""
        raw = self._run(wav_path, SHORT_KEYS, sex)
        return PartialVoiceResult(
            talk=talk,
            start_at=start_at,
            window_length=self._length(wav_path),
            **self._shared_measures(raw),
        )

    def get_long_analysis(self, wav_path: str | Path, talk: Talk, sex: str | None = None) -> FullVoiceResult:
        """The whole of `talk`, as an unsaved FullVoiceResult; the caller saves
        it. The short measures plus pauses and loudness. `sex`: the speaker's, for the tool."""
        raw = self._run(wav_path, LONG_KEYS, sex)
        minutes = self._length(wav_path).total_seconds() / 60
        if raw["RMSmean"] <= 0:
            raise VoiceAnalysisError(f"{Path(wav_path).name} is silent (RMS 0), so there is no loudness.")

        return FullVoiceResult(
            talk=talk,
            **self._shared_measures(raw),
            mean_pause_duration=raw["meanPauseDuration"],
            pause_frequency=raw["pauseCount"] / minutes,
            # RMS is relative to full scale (0..1), so this is dBFS, not calibrated dB SPL.
            spl_dbfs=20 * math.log10(raw["RMSmean"]),
        )

    def _length(self, wav_path: str | Path) -> timedelta:
        """How long the WAV is. Raises VoiceAnalysisError if it can't be read
        or has no audio."""
        try:
            with wave.open(str(wav_path), "rb") as audio:
                seconds = audio.getnframes() / audio.getframerate()
        except (wave.Error, EOFError, OSError) as exc:
            raise VoiceAnalysisError(f"Can't read the length of {Path(wav_path).name}: {exc}") from exc
        if seconds <= 0:
            raise VoiceAnalysisError(f"{Path(wav_path).name} has no audio.")
        return timedelta(seconds=seconds)

    def _shared_measures(self, raw: dict[str, float]) -> dict[str, float]:
        """The tool's keys turned into the fields both result models share."""
        return {
            "mean_f0": raw["meanF0"],
            "f0_range_q90_q10": raw["F0q90"] - raw["F0q10"],
            "mean_f1": raw["meanF1"],
            "mean_f2": raw["meanF2"],
            "mean_f3": raw["meanF3"],
            # The mock gives the uncorrected H1-H2 and H1-A3. The real tool
            # should give the formant-corrected ones (H1*-H2*, H1*-A3*).
            "h1_h2_corrected": raw["H1-H2"],
            "h1_a3_corrected": raw["H1-A3"],
            "mean_speaking_rate": raw["meanSpeakingRate"],
        }

    def _run(self, wav_path: str | Path, required: tuple[str, ...],
             sex: str | None = None) -> dict[str, float]:
        """Runs the tool on `wav_path` (with `sex` in VOICE_SEX, if given) and
        returns its output as {key: number}.
        Raises VoiceAnalysisError when the tool is missing, fails, hangs,
        skips the file, writes nothing, or writes something unreadable or
        without the `required` keys."""
        wav_path = Path(wav_path)
        if not self.script.is_file():
            raise VoiceAnalysisError(f"The voice analysis tool isn't there: {self.script}")
        if not wav_path.is_file():
            raise VoiceAnalysisError(f"The audio file isn't there: {wav_path}")

        with tempfile.TemporaryDirectory() as work:
            # The tool writes its .txt next to its input, so it gets a copy in
            # a folder of our own; the output never lands next to the original.
            audio = Path(work) / wav_path.name
            shutil.copyfile(wav_path, audio)

            if self.runner is not None:
                # The session's tool, kept loaded, with the speaker's sex it
                # was started with (VoiceRunner.sex, not `sex`): what it
                # printed is in the live process's log.
                self.runner.run(audio, self.timeout)
                printed = "(see the live process's log)"
            else:
                try:
                    # As a program, from its own folder: its __main__ finds its
                    # setup and log there, as when it is run by hand.
                    result = subprocess.run(
                        [self.python, str(self.script), str(audio)],
                        capture_output=True, text=True, timeout=self.timeout, cwd=self.script.parent,
                        env=dict(os.environ, VOICE_SEX=sex) if sex else None)
                except subprocess.TimeoutExpired as exc:
                    raise VoiceAnalysisError(
                        f"The voice analysis of {wav_path.name} took longer than {self.timeout} s.") from exc
                except OSError as exc:
                    raise VoiceAnalysisError(f"Can't start {self.python}: {exc}") from exc

                if result.returncode != 0:
                    raise VoiceAnalysisError(
                        f"The voice analysis of {wav_path.name} failed (exit code {result.returncode}):\n"
                        f"{result.stderr[-STDERR_TAIL:]}")
                printed = (result.stdout + result.stderr)[-STDERR_TAIL:]

            output = Path(f"{audio}.txt")
            if not output.is_file():
                # Skipped, or wrote somewhere else: what it printed says why.
                raise VoiceAnalysisError(
                    f"The voice analysis of {wav_path.name} wrote no output. It printed:\n{printed}")
            lines = output.read_text(encoding="utf-8").splitlines()

        if (len(lines) < 2 or not lines[0].startswith("features:")
                or not lines[1].startswith("values:")):
            raise VoiceAnalysisError(
                f"Unexpected output for {wav_path.name}: needs a 'features:' and a 'values:' line.")
        keys = lines[0].split("\t")[1:]
        values = lines[1].split("\t")[1:]
        if len(keys) != len(values):
            raise VoiceAnalysisError(
                f"Unexpected output for {wav_path.name}: {len(keys)} features but {len(values)} values.")

        raw = {}
        for key, value in zip(keys, values):
            try:
                number = float(value)
            except ValueError:
                raise VoiceAnalysisError(
                    f"Unexpected output for {wav_path.name}: {key} is {value!r}, not a number.") from None
            if not math.isfinite(number):
                raise VoiceAnalysisError(f"Unexpected output for {wav_path.name}: {key} is {value}.")
            raw[key] = number

        missing = [key for key in required if key not in raw]
        if missing:
            raise VoiceAnalysisError(
                f"The voice analysis of {wav_path.name} is missing: {', '.join(missing)}.")
        return raw
