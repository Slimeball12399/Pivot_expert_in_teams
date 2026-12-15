"""Scores from the voice measures and the stability measures, with the bands
in the VOICE_RANGES_FILE (default core/voice_ranges.json) and the
STABILITY_RANGES_FILE (default core/stability_ranges.json), both in settings
and .env. One way of scoring for both: only the bands differ.

One measure: 100 anywhere inside its good band. Outside it the score falls
along a normal (bell) curve with the distance from the good band, scaled so
it is MEDIUM_EDGE_SCORE (50) exactly at the edge of the medium band: 100 good,
50 to 100 medium, under 50 bad, nearing 0 further out (twice as far as the
medium edge: 6.25). A one-sided band (a null limit) only falls on its open
side: half a bell. The overall score is the mean of the measures scored.

The same for every kind of result: a window (PartialVoiceResult,
PartialStabilityResult) is scored on the measures it has, with a measure's
"partial" bands if the file gives them, else its usual ones; a full result
(FullVoiceResult, FullStabilityResult) also has the measures only scored on
the whole talk. Measures with bands per sex (men, women) need the speaker's
sex; without it they are left out, and only the measures the same for
everyone (both) count. Every stability measure is the same for everyone.
How the stability measures are calculated and why: the stability measures
document.

signed_score gives the same as -10 to +10 for the live voice graph's lines
(PartialVoiceResult.pace_score, pitch_variation_score): 0 inside good, -5 or
+5 at the medium edge, nearing -10 or +10 further out; minus below the good
band (too slow, too flat), plus above it.

Nothing is saved here: the caller puts the scores where they belong.
"""
import json
import math
from pathlib import Path

from django.conf import settings

from core.models import PartialStabilityResult, PartialVoiceResult

# The bands of both files in one lookup, keyed by the results' field names
# (voice and stability fields don't share names). Read once when the module
# loads. Change a file, restart the process.
RANGES = {}
for ranges_file in (settings.VOICE_RANGES_FILE, settings.STABILITY_RANGES_FILE):
    for key, entry in json.loads(Path(ranges_file).read_text(encoding="utf-8")).items():
        if not key.startswith("_"):
            if key in RANGES:
                raise ValueError(f"{key} has bands in two ranges files")
            RANGES[key] = entry

# The overall stability score's levels: from the "_score_levels" entry of the
# stability ranges file (good from, medium from).
SCORE_LEVELS = json.loads(Path(settings.STABILITY_RANGES_FILE).read_text(encoding="utf-8"))["_score_levels"]


def pause_rhythm_bands(duration: dict, frequency: dict) -> dict:
    """The ranges entry of pause rhythm, the seconds of each minute spent
    pausing (the Pause Rhythm tile, GraphsService): mean pause duration times
    pauses per minute, so the two entries' bands multiplied, low with low and
    high with high, an open side (null) staying open; for each group both
    entries have (both, men, women)."""
    rhythm = {"label": "Pause time per minute", "unit": "s/min"}
    for group in ("both", "men", "women"):
        if group in duration and group in frequency:
            rhythm[group] = {}
            for level in ("good", "medium"):
                rhythm[group][level] = {}
                for side in ("low", "high"):
                    a, b = duration[group][level][side], frequency[group][level][side]
                    rhythm[group][level][side] = None if a is None or b is None else a * b
    return rhythm


# Not a field of the results, so not part of the voice score. A
# "pause_seconds_per_minute" entry in the file takes the calculated one's place.
if "pause_seconds_per_minute" not in RANGES and "mean_pause_duration" in RANGES and "pause_frequency" in RANGES:
    RANGES["pause_seconds_per_minute"] = pause_rhythm_bands(RANGES["mean_pause_duration"], RANGES["pause_frequency"])

# The speaker's sex as stored (SpeakerProfile.sex) to its group in the ranges
# file, which keeps "men" and "women" (the tool's own voice_ranges.json too).
RANGES_GROUP = {"male": "men", "female": "women"}

# The score at the edge of the medium band.
MEDIUM_EDGE_SCORE = 50
# How many standard deviations the medium edge is from the good band, so that
# 100 * exp(-spread² / 2) is MEDIUM_EDGE_SCORE there.
SPREAD = math.sqrt(2 * math.log(100 / MEDIUM_EDGE_SCORE))


# A measure's change counts as better or worse only when its score (0 to
# 100) moves at least this much; smaller changes are neither.
MEANINGFUL_SCORE_CHANGE = 5

# Shorter units for the detailed tables, where the ranges files' are long.
SHORT_UNITS = {
    "mean_speaking_rate": "syl/s",
    "pause_frequency": "p/m",
}


def score_measure(key: str, value: float | None, sex: str | None = None, partial: bool = False) -> float | None:
    """One measure's score, 0 to 100, or None when it can't be scored: no value,
    no bands for it, or bands per sex and no `sex` ("male" or "female", the
    speaker's SpeakerProfile.sex) given.
    `partial`: a window's measure, scored with the measure's "partial" bands
    if it has them."""
    entry = RANGES.get(key)
    if entry is None or value is None:
        return None
    bands = entry.get("partial", entry) if partial else entry
    band = bands.get("both") or bands.get(RANGES_GROUP.get(sex))
    if band is None:
        return None
    good, medium = band["good"], band["medium"]

    if good["low"] is not None and value < good["low"]:
        distance, edge = good["low"] - value, good["low"] - medium["low"]
    elif good["high"] is not None and value > good["high"]:
        distance, edge = value - good["high"], medium["high"] - good["high"]
    else:
        return 100.0
    if edge <= 0:
        # No medium band on this side: straight from good to bad.
        return 0.0
    sigma = edge / SPREAD
    return 100 * math.exp(-0.5 * (distance / sigma) ** 2)


def measure_change(key: str, first: float | None, latest: float | None, sex: str | None = None) -> dict:
    """One measure's row in the detailed tables: {"key", "label", "unit"
    (short), "first", "latest" (2 decimals), "change" (latest - first),
    "improved"}. "improved" is judged by the measure's score, not its value
    (more is not always better): True when the score went up by at least
    MEANINGFUL_SCORE_CHANGE, False when it went down by as much, None for a
    smaller change or one that can't be told (a value missing, no bands for
    the measure, or bands per sex and no `sex`)."""
    change = improved = None
    if first is not None and latest is not None:
        change = round(latest - first, 2)
        first_score = score_measure(key, first, sex)
        latest_score = score_measure(key, latest, sex)
        if (first_score is not None and latest_score is not None
                and abs(latest_score - first_score) >= MEANINGFUL_SCORE_CHANGE):
            improved = latest_score > first_score
    return {
        "key": key,
        "label": RANGES[key].get("label", key),
        "unit": SHORT_UNITS.get(key, RANGES[key].get("unit", "")),
        "first": round(first, 2) if first is not None else None,
        "latest": round(latest, 2) if latest is not None else None,
        "change": change,
        "improved": improved,
    }


def score_result(result, sex: str | None = None) -> dict:
    """The scores of a voice or stability result (partial or full):
    {"measures": {field: score or None}, "score": the mean of the measures
    scored, or None if none could be}; the caller puts "score" in the
    result's voice_score or stability_score. Only the measures the result has
    (a voice window has no pauses or loudness, a stability window no tilt SD,
    wrong-way pressure or reaction time)."""
    partial = isinstance(result, (PartialVoiceResult, PartialStabilityResult))
    measures = {key: score_measure(key, getattr(result, key), sex, partial)
                for key in RANGES if hasattr(result, key)}
    scored = [score for score in measures.values() if score is not None]
    return {"measures": measures, "score": sum(scored) / len(scored) if scored else None}


def measure_level(key: str, value: float | None, sex: str | None = None, partial: bool = False) -> str | None:
    """Which of the measure's bands the value is in: "good" (inside good),
    "medium" (inside medium, outside good) or "bad" (outside both), straight
    from the ranges file; None when it can't be scored (as score_measure)."""
    entry = RANGES.get(key)
    if entry is None or value is None:
        return None
    bands = entry.get("partial", entry) if partial else entry
    band = bands.get("both") or bands.get(RANGES_GROUP.get(sex))
    if band is None:
        return None
    good, medium = band["good"], band["medium"]
    if (good["low"] is None or value >= good["low"]) and (good["high"] is None or value <= good["high"]):
        return "good"
    if (medium["low"] is None or value >= medium["low"]) and (medium["high"] is None or value <= medium["high"]):
        return "medium"
    return "bad"


def score_level(score: float | None) -> str | None:
    """The level of an overall stability score (0 to 100), on its own, not from
    its measures' levels (they can all be bad while the score is good):
    "good" from SCORE_LEVELS["good"] up, "medium" from SCORE_LEVELS["medium"]
    up, else "bad"; None without a score."""
    if score is None:
        return None
    if score >= SCORE_LEVELS["good"]:
        return "good"
    if score >= SCORE_LEVELS["medium"]:
        return "medium"
    return "bad"


def signed_score(key: str, value: float | None, sex: str | None = None, partial: bool = False) -> float | None:
    """score_measure as -10 to +10: 0 inside good, 10 * (1 - score / 100)
    outside it (5 at the medium edge), negative below the good band and
    positive above it. None when the measure can't be scored."""
    score = score_measure(key, value, sex, partial)
    if score is None or score == 100:
        return None if score is None else 0.0
    bands = RANGES[key].get("partial", RANGES[key]) if partial else RANGES[key]
    good = (bands.get("both") or bands[RANGES_GROUP[sex]])["good"]
    below = good["low"] is not None and value < good["low"]
    return (-1 if below else 1) * 10 * (1 - score / 100)
