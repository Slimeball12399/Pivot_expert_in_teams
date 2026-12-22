"""The stability measures from a board's samples, as core/Stability
measures.md defines them, turned into the stability result models in
core/models/results.py (PartialStabilityResult, FullStabilityResult).

Like VoiceAnalysis for the voice: samples in, unsaved results out. Nothing
is fetched, scored or saved here; the caller does that (the worker's job in
AnalysisService for the whole talk, the live process for its windows). Plain
Python, fast enough to run where it is called (about 2 ms for a 5 s window,
a quarter of a second for 10 minutes), so no process or thread of its own.

The samples: anything with cop_x, cop_y (mm), roll, pitch (deg) and its time,
either `time` (a datetime, as telemetry.StabilitySample) or `t_us` (the
board's microseconds, as live.board_comms.protocol.Sample).

The steps, each in a function of its own below, named as in the md:
  1. _segments: in time order, cut where two samples are more than
     GAP_SECONDS apart (missing samples, a pause): nothing is calculated
     across a gap.
  2. _low_pass: the 10 Hz filter on cop_x, cop_y, roll and pitch, per
     segment; forward only for a live window, forward and backward for the
     whole talk (no lag).
  3. The measures: _tilt, _time_at_centre, _sway_deviation, _sway_speed
     (the window's three scored ones) and _max_deviation (shown, not
     scored), and for the whole talk also _tilt_spread,
     _axis_stats (roll, pitch), _wrong_way_pressure and _reaction_time.

Signs, as the md assumes and the embedded team is still to confirm: positive
roll is the right side down, the same side as positive cop_x; positive pitch
the front down, the same side as positive cop_y.
"""
import json
import math
import statistics
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings

from core.models import FullStabilityResult, PartialStabilityResult, Talk

# The md's starting values, from the "_analysis" entry of the stability ranges
# file (STABILITY_RANGES_FILE, default core/stability_ranges.json), next to the
# bands they go with; what each one is, is in its "_about". Read once when the
# module loads: change the file, restart the process.
ANALYSIS = json.loads(Path(settings.STABILITY_RANGES_FILE).read_text(encoding="utf-8"))["_analysis"]
SAMPLE_RATE_HZ = ANALYSIS["sample_rate_hz"]
CUTOFF_HZ = ANALYSIS["cutoff_hz"]
GAP_SECONDS = ANALYSIS["gap_seconds"]
TILT_DEAD_ZONE_DEG = ANALYSIS["tilt_dead_zone_deg"]
COP_DEAD_ZONE_MM = ANALYSIS["cop_dead_zone_mm"]
SHORTEST_WOBBLE_SECONDS = ANALYSIS["shortest_wobble_seconds"]
MAX_TILT_DEG = ANALYSIS["max_tilt_deg"]
CENTRE_ZONE_DEG = ANALYSIS["centre_zone_deg"]
MIN_SAMPLES = ANALYSIS["min_samples"]


class StabilityAnalysisError(Exception):
    """The samples can't give stability results (too few). The message says why."""


class StabilityAnalysis:
    def get_short_analysis(self, samples, talk: Talk, start_at: datetime,
                           window_length: timedelta) -> PartialStabilityResult:
        """One window of `talk` (from start_at, UTC, window_length long) from its
        samples, as an unsaved PartialStabilityResult; the caller scores and
        saves it. The window's three measures; filtered forward only (live)."""
        segments = self._low_pass(self._segments(samples), both_ways=False)
        points = [point for segment in segments for point in segment]
        tilts = [self._tilt(roll, pitch) for _, _, _, roll, pitch in points]
        return PartialStabilityResult(
            talk=talk,
            start_at=start_at,
            window_length=window_length,
            time_at_centre=self._time_at_centre(tilts),
            sway_deviation=self._sway_deviation(points),
            sway_speed=self._sway_speed(segments),
            max_deviation=self._max_deviation(points),
        )

    def get_long_analysis(self, samples, talk: Talk) -> FullStabilityResult:
        """The whole of `talk` from its samples, as an unsaved
        FullStabilityResult; the caller scores and saves it. The window's
        three measures plus the breakdown only shown on the whole talk and
        the two control measures; filtered forward and backward (no lag)."""
        segments = self._low_pass(self._segments(samples), both_ways=True)
        points = [point for segment in segments for point in segment]
        tilts = [self._tilt(roll, pitch) for _, _, _, roll, pitch in points]
        tilt_sd, tilt_q25, tilt_q75 = self._tilt_spread(tilts)
        roll = self._axis_stats([roll for _, _, _, roll, _ in points])
        pitch = self._axis_stats([pitch for _, _, _, _, pitch in points])
        reaction_time, wobble_count = self._reaction_time(segments)
        return FullStabilityResult(
            talk=talk,
            time_at_centre=self._time_at_centre(tilts),
            sway_deviation=self._sway_deviation(points),
            sway_speed=self._sway_speed(segments),
            max_deviation=self._max_deviation(points),
            tilt_sd=tilt_sd,
            tilt_q25=tilt_q25,
            tilt_q75=tilt_q75,
            **{f"roll_{name}": value for name, value in roll.items()},
            **{f"pitch_{name}": value for name, value in pitch.items()},
            wrong_way_pressure=self._wrong_way_pressure(points),
            reaction_time=reaction_time,
            wobble_count=wobble_count,
        )

    # --- Before measuring ---

    def _segments(self, samples) -> list[list[tuple[float, float, float, float, float]]]:
        """The samples as (seconds, cop_x, cop_y, roll, pitch), in time order,
        cut into segments wherever two are more than GAP_SECONDS apart (the
        md's gaps: a jump in seq, a pause in the talk, a board drop), so
        nothing (the filter, a speed, a wobble) runs across a gap. Raises
        StabilityAnalysisError for fewer than MIN_SAMPLES samples."""
        points = sorted(
            (sample.t_us / 1_000_000 if hasattr(sample, "t_us") else sample.time.timestamp(),
             sample.cop_x, sample.cop_y, sample.roll, sample.pitch)
            for sample in samples)
        if len(points) < MIN_SAMPLES:
            raise StabilityAnalysisError(
                f"{len(points)} samples, at least {MIN_SAMPLES} ({MIN_SAMPLES / SAMPLE_RATE_HZ:g} s) are needed.")
        segments = [[points[0]]]
        for previous, point in zip(points, points[1:]):
            if point[0] - previous[0] > GAP_SECONDS:
                segments.append([])
            segments[-1].append(point)
        return segments

    def _low_pass(self, segments, both_ways: bool):
        """The md's filter on cop_x, cop_y, roll and pitch, each segment on its
        own: first order at CUTOFF_HZ,

            y = y + a * (x - y),   a = dt / (tau + dt),   tau = 1 / (2 pi CUTOFF_HZ)

        with dt the board's fixed sample time (1 / SAMPLE_RATE_HZ), starting
        from the first sample (no run-up from 0). Forward only: what a live
        window can do (about 16 ms of lag). both_ways: forward, then backward
        over the result, which cancels the lag (the whole talk)."""
        dt = 1 / SAMPLE_RATE_HZ
        tau = 1 / (2 * math.pi * CUTOFF_HZ)
        a = dt / (tau + dt)

        def forward(points):
            filtered = []
            values = list(points[0][1:])
            for time, *raw in points:
                values = [value + a * (x - value) for value, x in zip(values, raw)]
                filtered.append((time, *values))
            return filtered

        result = []
        for segment in segments:
            filtered = forward(segment)
            if both_ways:
                filtered = forward(filtered[::-1])[::-1]
            result.append(filtered)
        return result

    # --- The measures (the md's numbers 1 to 6) ---

    def _tilt(self, roll: float, pitch: float) -> float:
        """1. Tilt from level, in any direction, degrees:

            tilt = arccos(cos(roll) * cos(pitch))

        not roll + pitch (they are directions: roll 3 and pitch 3 is about 4.2,
        not 6). The product is held to 1, so rounding can't push it past."""
        product = math.cos(math.radians(roll)) * math.cos(math.radians(pitch))
        return math.degrees(math.acos(min(1.0, product)))

    def _time_at_centre(self, tilts: list[float]) -> float:
        """6. Time at centre: % of the time (0 to 100) the tilt is below a third
        of the board's maximum tilt (CENTRE_ZONE_DEG, the green zone). Every
        sample is the same 10 ms, so the share of samples is the share of time."""
        return 100 * sum(tilt < CENTRE_ZONE_DEG for tilt in tilts) / len(tilts)

    def _sway_deviation(self, points) -> float:
        """2. Sway deviation, mm: how far the weight was from the board centre,
        on average,

            sway_deviation = mean(sqrt(cop_x^2 + cop_y^2))

        from the board centre (not the speaker's own average position): weight
        held off centre is what tips the board."""
        return statistics.fmean(math.hypot(cop_x, cop_y) for _, cop_x, cop_y, _, _ in points)

    def _max_deviation(self, points) -> float:
        """2. Max deviation, mm: the furthest the weight got from the board
        centre,

            max_deviation = max(sqrt(cop_x^2 + cop_y^2))

        after the filter, so one noisy sample can't set it. Shown, not scored:
        a single moment decides it (the md's "left out on purpose")."""
        return max(math.hypot(cop_x, cop_y) for _, cop_x, cop_y, _, _ in points)

    def _sway_speed(self, segments) -> float | None:
        """3. Sway speed, mm/s: the distance the weight travelled over the time,

            sway_speed = sum(sqrt(dcop_x^2 + dcop_y^2)) / duration

        within each segment only (never across a gap), the duration being the
        time the segments cover. None when no segment has two samples."""
        distance = 0.0
        duration = 0.0
        for segment in segments:
            for previous, point in zip(segment, segment[1:]):
                distance += math.hypot(point[1] - previous[1], point[2] - previous[2])
            duration += segment[-1][0] - segment[0][0]
        return distance / duration if duration > 0 else None

    def _tilt_spread(self, tilts: list[float]) -> tuple[float, float, float]:
        """1. The tilt's spread on the whole talk, degrees: standard deviation,
        lower and upper quartile. No min or max: min is always about 0 (the
        board keeps passing level) and max is a single moment."""
        q25, _, q75 = statistics.quantiles(tilts, n=4, method="inclusive")
        return statistics.pstdev(tilts), q25, q75

    def _axis_stats(self, values: list[float]) -> dict[str, float]:
        """1. Roll or pitch on its own, signed, degrees: min, max, mean,
        standard deviation and the quartiles. Roll min is the furthest left,
        max the furthest right (pitch: back, front); the mean is the side
        leaned to on average. Min and max are single moments: shown, not scored."""
        q25, _, q75 = statistics.quantiles(values, n=4, method="inclusive")
        return {"min": min(values), "max": max(values), "mean": statistics.fmean(values),
                "sd": statistics.pstdev(values), "q25": q25, "q75": q75}

    def _pushes_wrong_way(self, point) -> bool:
        """4. Whether the weight is on the side the board is already tipping to,
        pushing it further:

            cop_x * roll + cop_y * pitch > 0

        only while the board is off level (tilt above TILT_DEAD_ZONE_DEG) and the
        weight off centre (above COP_DEAD_ZONE_MM), so noise around level
        doesn't count."""
        _, cop_x, cop_y, roll, pitch = point
        return (self._tilt(roll, pitch) > TILT_DEAD_ZONE_DEG
                and math.hypot(cop_x, cop_y) > COP_DEAD_ZONE_MM
                and cop_x * roll + cop_y * pitch > 0)

    def _wrong_way_pressure(self, points) -> float:
        """4. Wrong-way pressure: % of the time (0 to 100) the weight pushes the
        board the way it is already tipping (_pushes_wrong_way). Pivot's own
        measure, not validated yet."""
        return 100 * sum(self._pushes_wrong_way(point) for point in points) / len(points)

    def _reaction_time(self, segments) -> tuple[float | None, int]:
        """5. Reaction time, seconds, and how many wobbles: for each wobble, how
        long from the board starting to tip (the weight on its side, above the
        dead zones: wrong-way pressure starting) until the weight is on the
        other side (wrong-way pressure ending). The median over all wobbles,
        so one missed wobble doesn't skew it; wobbles shorter than
        SHORTEST_WOBBLE_SECONDS are noise and left out, and one still going at
        the end of a segment (no end seen) isn't counted. None and 0 without
        wobbles. Pivot's own measure, not validated yet: two views of the
        same thing as wrong-way pressure (how long each wrong-way stretch
        lasts, against all of them added up)."""
        durations = []
        for segment in segments:
            started = None
            for point in segment:
                if self._pushes_wrong_way(point):
                    if started is None:
                        started = point[0]
                elif started is not None:
                    if point[0] - started >= SHORTEST_WOBBLE_SECONDS:
                        durations.append(point[0] - started)
                    started = None
        return (statistics.median(durations) if durations else None), len(durations)
