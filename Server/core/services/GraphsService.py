"""The graphs as the config the charts take, so every page and endpoint that
shows them builds them the same way: a talk's (the timeline charts and score
rings) and a speaker's progress (the progress chart).

The caller has already checked the user may see the talk (get_talk) or the
speaker.
"""

from core.models import Talk
from core.services.ScoresService import measure_level, score_measure

# The band on the 0 to 100 graph scale: a window score of 50 or more is good
# or medium (ScoresService: 50 at the medium edge), under 50 bad. Until each
# speaker has their own range from earlier talks.
USUAL_RANGE = {"low": 50, "high": 100}

# The four tiles next to the Speech ring, from the
# talk's full voice result: (key, label, measure in the ranges file, unit).
# pause_seconds_per_minute isn't a field: mean pause duration times pauses
# per minute, the seconds of each minute spent pausing.
VOICE_TILES = [
    ("pitch_range", "Pitch Range", "f0_range_q90_q10", "Hz"),
    ("loudness", "Loudness", "spl_dbfs", "dB"),
    ("pause_rhythm", "Pause Rhythm", "pause_seconds_per_minute", "s/min"),
    ("pace", "Pace", "mean_speaking_rate", "syl/s"),
]

# The four tiles next to the Stability ring, from the talk's full stability
# result: (key, label, measure in the ranges file, unit). Max deviation has
# no bands (shown, not scored), so its score and level are None.
STABILITY_TILES = [
    ("sway_deviation", "Sway Deviation", "sway_deviation", "mm"),
    ("sway_speed", "Sway Speed", "sway_speed", "mm/s"),
    ("time_at_centre", "Time Centred", "time_at_centre", "%"),
    ("max_deviation", "Max Deviation", "max_deviation", "mm"),
]


def get_talk_graphs(talk: Talk | None) -> dict:
    """The graphs of `talk`, a talk from get_talk() (its partial voice results
    prefetched in time order), for a page's context or as JSON:

    - `talk`: {"id", "number" (its place in the session, 1 to n, discarded
      talks included, so a talk keeps its number when an earlier one is
      discarded), "started_at", "length" (seconds, pauses included),
      "board_mode" ("passive" or "active") and "difficulty" (1 to 5), what the
      board was set to when the talk started},
      or None for no talk (then the graphs are empty)
    - `voice_config`: on the same 0 to 100 scale as stability, each partial
      result's voice_score (0 to 100, ScoresService) at the end of its
      window, in seconds from the start of the talk (real time, so pauses
      count). A window scores the audio before its point, so the first one is
      at 10 s (the shortest window), as on the live graph. Each pause adds a
      gap, [its start, None], so the line stops there and starts again with
      the first window after it, instead of running across the pause. The band is the usual range
      (USUAL_RANGE); the points outside it are marker dots, which the chart
      colours yellow below it (below usual) and blue above it
    - `stability_config`: the same for stability: each partial stability
      result's stability_score (0 to 100) at the end of its 5 s window (5,
      10, 15 s ...), the same gaps at the pauses, band and marker dots, on
      the same time axis (the session page's talk slider takes its length
      from it)
    - `speech_score`: the talk's overall voice score, 0 to 100, rounded
    - `voice_tiles`: the four tiles (VOICE_TILES), each {"key", "label",
      "unit", "value" (the measured value, 1 decimal), "score" (its score,
      0 to 100, rounded), "level" ("good", "medium" or "bad": the band of the
      ranges file the value is in)}; value, score and level None without a
      full voice result (or a measure it lacks, or no bands for it)
    - `stability_score`: the talk's overall stability score, 0 to 100,
      rounded (its full stability result), next to speech_score; None until
      the worker's stability job has saved it (or without a board)
    - `stability_tiles`: the four tiles next to the Stability ring
      (STABILITY_TILES), the same shape as voice_tiles, from the talk's full
      stability result; value, score and level None without one (and always
      for max deviation: it has no bands)

    The time axis is the talk's real length (recorded time plus its pauses),
    shown one minute at a time (window 60 s, ticks every 10 s): the chart
    moves on to the next minute when the playhead crosses into it.
    """
    # Without a talk: empty graphs, one minute long.
    meta = None
    length = 60
    voice_points = []
    stability_points = []
    speech_score = None
    stability_score = None
    result = None
    stability = None
    sex = None
    if talk is not None:
        # The speaker's sex picks the tiles' bands (get_talk selects the speaker).
        sex = talk.session.speaker.sex
        voice_points = [
            [round((window.start_at + window.window_length - talk.started_at).total_seconds(), 1),
             round(window.voice_score, 1)]
            for window in talk.partial_voice_results.all() if window.voice_score is not None
        ]
        stability_points = [
            [round((window.start_at + window.window_length - talk.started_at).total_seconds(), 1),
             round(window.stability_score, 1)]
            for window in talk.partial_stability_results.all() if window.stability_score is not None
        ]
        pauses = list(talk.pauses.all())
        # A gap at each pause (None: no value), in its place on the time axis, on both lines.
        gaps = [[round((pause.paused_at - talk.started_at).total_seconds(), 1), None] for pause in pauses]
        voice_points = sorted(voice_points + gaps, key=lambda point: point[0])
        stability_points = sorted(stability_points + gaps, key=lambda point: point[0])
        paused = sum(((pause.resumed_at - pause.paused_at).total_seconds()
                      for pause in pauses if pause.resumed_at), 0)
        length = round(talk.duration.total_seconds() + paused) if talk.duration else 60
        result = getattr(talk, "full_voice_result", None)
        speech_score = result.voice_score if result is not None else None
        stability = getattr(talk, "full_stability_result", None)
        stability_score = stability.stability_score if stability is not None else None
        meta = {
            "id": talk.id,
            "number": talk.session.talks.filter(started_at__lte=talk.started_at).count(),
            "started_at": talk.started_at,
            "length": length,
            "board_mode": talk.board_mode,
            "difficulty": talk.difficulty,
        }
    x = {"min": 0, "max": length, "interval": 10, "window": 60}

    tiles = []
    for key, label, measure, unit in VOICE_TILES:
        value = None
        if result is not None and measure == "pause_seconds_per_minute":
            if result.mean_pause_duration is not None and result.pause_frequency is not None:
                value = result.mean_pause_duration * result.pause_frequency
        elif result is not None:
            value = getattr(result, measure)
        score = score_measure(measure, value, sex)
        tiles.append({
            "key": key, "label": label, "unit": unit,
            "value": round(value, 1) if value is not None else None,
            "score": round(score) if score is not None else None,
            "level": measure_level(measure, value, sex),
        })

    stability_tiles = []
    for key, label, measure, unit in STABILITY_TILES:
        value = getattr(stability, measure) if stability is not None else None
        score = score_measure(measure, value, sex)
        stability_tiles.append({
            "key": key, "label": label, "unit": unit,
            "value": round(value, 1) if value is not None else None,
            "score": round(score) if score is not None else None,
            "level": measure_level(measure, value, sex),
        })

    return {
        "talk": meta,
        "voice_config": {
            "measure": "speech",
            "x": x,
            "y": {"min": 0, "max": 100, "interval": 20},
            "target": USUAL_RANGE,
            "points": voice_points,
            "markers": [point for point in voice_points
                        if point[1] is not None and not USUAL_RANGE["low"] <= point[1] <= USUAL_RANGE["high"]],
            "time": 0,
        },
        "stability_config": {
            "measure": "stability",
            "x": x,
            "y": {"min": 0, "max": 100, "interval": 20},
            "target": USUAL_RANGE,
            "points": stability_points,
            "markers": [point for point in stability_points
                        if point[1] is not None and not USUAL_RANGE["low"] <= point[1] <= USUAL_RANGE["high"]],
            "time": 0,
        },
        "speech_score": round(speech_score) if speech_score is not None else None,
        "voice_tiles": tiles,
        "stability_score": round(stability_score) if stability_score is not None else None,
        "stability_tiles": stability_tiles,
    }


def get_progress_graph(progress: dict) -> dict:
    """The progress graph's config, from a speaker's progress (get_progress),
    for the page or as JSON:

    - "labels": one per point, its day: the Monday of a week or the day of a
      session ("8 Dec"), with the year when the range spans more than one
    - "speech", "stability": each point's score, 0 to 100; None is a gap
    - "per": "week" or "session"
    - "y": the axis, 0 to 100
    """
    points = progress["points"]
    with_year = progress["start"].year != progress["end"].year
    labels = []
    for point in points:
        day = point["start"] if progress["per"] == "week" else point["date"]
        labels.append(f"{day.day} {day:%b}" + (f" {day.year}" if with_year else ""))
    return {
        "labels": labels,
        "speech": [point["speech"] for point in points],
        "stability": [point["stability"] for point in points],
        "per": progress["per"],
        "y": {"min": 0, "max": 100, "interval": 20},
    }
