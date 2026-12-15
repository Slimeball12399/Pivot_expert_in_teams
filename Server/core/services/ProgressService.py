"""A speaker's progress over time, from the scores of their talks: one week's
scores and the overview under their profile (the data cards on a speaker's
page, the users table and the home cards: one fetch for one or many
speakers, then one calculation), their trend over the last weeks, and the
points of the progress graph with the first and latest detailed results. For the web pages and the app alike;
nothing is saved here.

No queries in this module: the data comes from ProgressDataService, which only
fetches, and this module only calculates over it.

Only talks that count are used: in finished sessions, not discarded. Their
scores and measures are those of their full voice and full stability results
(a talk without one simply doesn't count for that score). A talk belongs to
the day its session started. Weeks run Monday to Sunday, in UTC.

`trainer` (an AdminProfile) keeps it to that trainer's sessions, as on a
speaker's page; None takes all of the speaker's sessions, as for the speaker
themselves. The caller has already checked the user may see the speaker.
"""
from datetime import datetime, time, timedelta, timezone as dt_timezone

from django.core.exceptions import ValidationError
from django.utils import timezone

from core.services.ProgressDataService import (
    STABILITY_MEASURES,
    VOICE_MEASURES,
    fetch_first_talk_day,
    fetch_measure_averages,
    fetch_progress_points,
    fetch_speaker_sex,
    fetch_speakers_data,
)
from core.services.ScoresService import MEANINGFUL_SCORE_CHANGE, measure_change

# calculate_summaries: a score is compared with the average of the talks of
# the weeks before its week, up to this many. So this week and this many
# weeks before it are fetched, no more.
COMPARE_WEEKS = 4

# get_progress: "per" a point, and the periods it can show, back from the end
# (None: all time, from the first counted talk).
PER = ["week", "session"]
PERIODS = {
    "4w": timedelta(weeks=4),
    "8w": timedelta(weeks=8),
    "6m": timedelta(days=182),
    "all": None,
}
DEFAULT_PER = "week"
DEFAULT_PERIOD = "8w"
# Error code (ValidationError.code) the web views and the API react to.
INVALID_RANGE = "invalid_range"


def calculate_summaries(data, speaker_ids) -> dict:
    """The one calculation, over the data of ProgressDataService.fetch_speakers_data (no queries,
    so it works the same for one speaker or many, and can be tried with a
    hand-made `data`): {speaker id: {"overview", "trend"}}.

    Each score on its own: the speaker's latest week with a score (this
    week, else the latest earlier one fetched) against the average of their
    talks in the up to COMPARE_WEEKS weeks before it that have talks. The
    change is the difference of the two rounded scores; with no earlier week
    there is none.

    "overview", what the data cards under a speaker's profile and the speaker
    columns of the users table show:
    - "week_start", "week_end": this week, Monday to Sunday
    - "speech", "stability": {"score": the latest week's average (0 to 100,
      rounded), "change", "week_start", "week_end": that week, "current":
      whether that is this week, "since": the Monday of the earliest week the
      change is against}; None where there is no score or no change
    - "sessions": {"finished": how many finished sessions they have,
      "deleted": how many were deleted}, all time
    - "last_session": {"started_at"} of the latest session that started,
      deleted ones left out; None without one

    "trend", how they are doing, for the main screen and the users table:
    - "speech", "stability": {"now", "before", "change", "status"}: the two
      scores, the change and its status (as below)
    - "change": the mean of the changes there are (one measure's alone if the
      other can't be told), None if neither can
    - "status": "improving" when change is at least MEANINGFUL_SCORE_CHANGE,
      "needs_help" when it is at least that much below zero, else
      "stagnating"; None when there is no change to judge
    """
    week_start = data["week_start"]
    summaries = {}
    for speaker_id in speaker_ids:
        key = str(speaker_id)
        weeks = data["weeks"].get(key, {})
        scores = {}
        trend = {}
        changes = []
        for measure in ("speech", "stability"):
            scored = sorted(week for week, row in weeks.items()
                            if week <= week_start and row[f"{measure}_n"])
            latest = scored[-1] if scored else week_start
            # The weeks before the latest, up to COMPARE_WEEKS back, averaged over their talks.
            before = [week for week in scored if latest - timedelta(weeks=COMPARE_WEEKS) <= week < latest]
            score = earlier = change = None
            if scored:
                score = round(weeks[latest][f"{measure}_sum"] / weeks[latest][f"{measure}_n"])
            if before:
                earlier = round(sum(weeks[week][f"{measure}_sum"] for week in before)
                                / sum(weeks[week][f"{measure}_n"] for week in before))
                change = score - earlier
                changes.append(change)
            scores[measure] = {
                "score": score,
                "change": change,
                "week_start": latest,
                "week_end": latest + timedelta(days=6),
                "current": latest == week_start,
                "since": before[0] if before else None,
            }
            trend[measure] = {"now": score, "before": earlier, "change": change}
        trend["change"] = round(sum(changes) / len(changes), 1) if changes else None
        # Each measure's and the combined change judged the same way.
        for entry in (trend["speech"], trend["stability"], trend):
            change = entry["change"]
            if change is None:
                entry["status"] = None
            elif change >= MEANINGFUL_SCORE_CHANGE:
                entry["status"] = "improving"
            elif change <= -MEANINGFUL_SCORE_CHANGE:
                entry["status"] = "needs_help"
            else:
                entry["status"] = "stagnating"

        count = data["counts"].get(key, {})
        last_started = count.get("last_started")
        summaries[speaker_id] = {
            "overview": {
                "week_start": week_start,
                "week_end": week_start + timedelta(days=6),
                **scores,
                "sessions": {"finished": count.get("finished", 0), "deleted": count.get("deleted", 0)},
                "last_session": {"started_at": last_started} if last_started else None,
            },
            "trend": trend,
        }
    return summaries


def get_speakers_summary(speaker_ids, day=None, trainer=None) -> dict:
    """For many speakers at once (a page of the users table, the home cards):
    {speaker id: {"overview", "trend"}} (see calculate_summaries), from four
    queries however many speakers. `day` (default today, UTC) is the day the
    week and the last weeks are counted from."""
    speaker_ids = list(speaker_ids)
    data = fetch_speakers_data(speaker_ids, day or timezone.now().date(), COMPARE_WEEKS, trainer)
    return calculate_summaries(data, speaker_ids)


def get_speaker_summary(speaker_id, day=None, trainer=None) -> dict:
    """get_speakers_summary for one speaker, e.g. their own page: the same
    fetch and the same calculation, with a list of one."""
    return get_speakers_summary([speaker_id], day, trainer)[speaker_id]


def get_progress(speaker_id, per=DEFAULT_PER, period=DEFAULT_PERIOD, start=None, end=None,
                 trainer=None) -> dict:
    """The speaker's progress over a range, for the progress graph and the
    detailed tables under it.

    The range: `start` and `end` (dates) when given, else `period` (one of
    PERIODS) back from `end` (default today, UTC); "all" starts at their
    first counted talk. It never starts before that first talk, so a period
    longer than their history shows only as much as they have (none: just
    `end`). Per week, it widens to whole weeks: start back to its Monday,
    end on to its Sunday. Raises ValueError for an unknown per
    or period, ValidationError (INVALID_RANGE) for an end before the start.

    - "per", "period" (None for a range given by dates), "start", "end"
    - "points": per week, every week of the range, {"start" (Monday), "end"
      (Sunday), "speech", "stability", "talks"}: the averages of all the
      counted talks of that week's sessions (of the talks, not of the session
      averages); a week without any has None (a gap in the graph). Per
      session, each finished session in the range, oldest first, {"id",
      "date" (when it started), "speech", "stability", "talks"}: the averages
      of its counted talks. Scores 0 to 100, rounded to 1 decimal
    - "first", "latest": the first and the latest point with a score, the
      same as in "points"; None when no point has one
    - "measures": {"voice": [...], "stability": [...]}, each measure of the
      full results that is scored: {"key", "label", "unit" (short), "first",
      "latest" (the averages over the talks of the first and the latest
      point, 2 decimals), "change" (latest - first), "improved" (True when
      the measure's score went up by at least MEANINGFUL_SCORE_CHANGE, False
      when it went down by as much, None for a smaller change or one that
      can't be told)}
    """
    if per not in PER:
        raise ValueError(f"Unknown per: {per}")
    if period not in PERIODS:
        raise ValueError(f"Unknown period: {period}")

    given = start is not None or end is not None
    end = end or timezone.now().date()
    # The range never reaches back before the first counted talk: a period
    # longer than their history shows only as much as they have.
    first_day = fetch_first_talk_day(speaker_id, trainer) or end
    if start is None:
        start = end - PERIODS[period] + timedelta(days=1) if PERIODS[period] is not None else first_day
    start = max(start, min(first_day, end))
    if end < start:
        raise ValidationError({"end": [ValidationError("The end is before the start.", code=INVALID_RANGE)]})
    if per == "week":
        start = start - timedelta(days=start.weekday())
        end = end + timedelta(days=6 - end.weekday())
    begin = datetime.combine(start, time.min, tzinfo=dt_timezone.utc)
    finish = datetime.combine(end + timedelta(days=1), time.min, tzinfo=dt_timezone.utc)

    rows = fetch_progress_points(speaker_id, per, begin, finish, trainer)
    if per == "week":
        weeks = {row["week"]: row for row in rows}
        points = []
        monday = start
        while monday <= end:
            row = weeks.get(monday, {})
            points.append({
                "start": monday,
                "end": monday + timedelta(days=6),
                "speech": round(row["speech"], 1) if row.get("speech") is not None else None,
                "stability": round(row["stability"], 1) if row.get("stability") is not None else None,
                "talks": row.get("talks", 0),
            })
            monday += timedelta(days=7)
    else:
        points = [
            {
                "id": row["id"],
                "date": row["date"],
                "speech": round(row["speech"], 1) if row["speech"] is not None else None,
                "stability": round(row["stability"], 1) if row["stability"] is not None else None,
                "talks": row["talks"],
            }
            for row in rows
        ]

    scored = [point for point in points
              if point["speech"] is not None or point["stability"] is not None]
    first = scored[0] if scored else None
    latest = scored[-1] if scored else None

    # The detailed measures: averaged over the talks of the first and the
    # latest point, then each change judged by the measure's score (the
    # speaker's sex picks the bands of the measures that have them per sex).
    averages = {}
    for name, point in (("first", first), ("latest", latest)):
        if point is None:
            averages[name] = {}
        elif per == "week":
            week_begin = datetime.combine(point["start"], time.min, tzinfo=dt_timezone.utc)
            averages[name] = fetch_measure_averages(
                speaker_id, week_begin, week_begin + timedelta(days=7), trainer=trainer)
        else:
            averages[name] = fetch_measure_averages(speaker_id, session_id=point["id"], trainer=trainer)
    sex = fetch_speaker_sex(speaker_id)
    measures = {"voice": [], "stability": []}
    for group, keys in (("voice", VOICE_MEASURES), ("stability", STABILITY_MEASURES)):
        for key in keys:
            measures[group].append(measure_change(
                key, averages["first"].get(key), averages["latest"].get(key), sex))

    return {
        "per": per,
        "period": None if given else period,
        "start": start,
        "end": end,
        "points": points,
        "first": first,
        "latest": latest,
        "measures": measures,
    }
