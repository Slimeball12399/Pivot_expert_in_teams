"""A speaker's progress over time, from the scores of their talks: one week's
scores and the overview under their profile (the data cards on a speaker's
page, later the users table), and the points of the progress graph with the
first and latest detailed results. For the web pages and the app alike;
nothing is saved here.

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
from django.db.models import Avg, Count, Q
from django.db.models.functions import TruncWeek
from django.utils import timezone

from accounts.models import SpeakerProfile
from core.models import FullStabilityResult, FullVoiceResult, Session, Talk
from core.services.ScoresService import MEANINGFUL_SCORE_CHANGE, RANGES, measure_change

# The talks that count, for Talk queries.
COUNTED_TALKS = Q(session__status=Session.Status.FINISHED) & ~Q(status=Talk.Status.DISCARDED)
# The same from a Session, for its talks.
COUNTED_SESSION_TALKS = ~Q(talks__status=Talk.Status.DISCARDED)

# get_speaker_overview: the score change is against the week this many weeks earlier.
CHANGE_WEEKS = 4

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
# get_score_trend: the length of each of the two stretches that are compared.
TREND_WEEKS = 4

# The detailed measures, in the order of the ranges files: the ones that are
# scored, so each change can be judged better or worse.
VOICE_MEASURES = [key for key in RANGES if hasattr(FullVoiceResult, key)]
STABILITY_MEASURES = [key for key in RANGES if hasattr(FullStabilityResult, key)]


def get_week_scores(speaker_id, day=None, trainer=None) -> dict:
    """The speaker's scores in one week: the average voice_score (speech) and
    stability_score (stability) of their counted talks that week, 0 to 100,
    rounded, or None without any. `day` is any day of the week (default
    today, UTC). {"week_start" (its Monday), "week_end" (its Sunday),
    "speech", "stability", "talks" (how many talks counted)}."""
    day = day or timezone.now().date()
    week_start = day - timedelta(days=day.weekday())
    begin = datetime.combine(week_start, time.min, tzinfo=dt_timezone.utc)
    talks = Talk.objects.filter(
        COUNTED_TALKS, session__speaker__user_id=speaker_id,
        session__started_at__gte=begin, session__started_at__lt=begin + timedelta(days=7))
    if trainer is not None:
        talks = talks.filter(session__trainer=trainer)
    scores = talks.aggregate(
        speech=Avg("full_voice_result__voice_score"),
        stability=Avg("full_stability_result__stability_score"),
        talks=Count("id"))
    return {
        "week_start": week_start,
        "week_end": week_start + timedelta(days=6),
        "speech": round(scores["speech"]) if scores["speech"] is not None else None,
        "stability": round(scores["stability"]) if scores["stability"] is not None else None,
        "talks": scores["talks"],
    }


def get_speaker_overview(speaker_id, day=None, trainer=None) -> dict:
    """What the data cards under a speaker's profile show, for the week of
    `day` (default this week, UTC):

    - "week_start", "week_end": that week, Monday to Sunday
    - "speech", "stability": {"score": that week's score (get_week_scores),
      "change": how much it went up (+) or down (-) against the week
      CHANGE_WEEKS weeks earlier, "week_start", "week_end", "current"}, None
      where a week has no score. Without a score this week, the latest earlier
      week that has one is used instead (each score on its own), "current"
      False, and its change is against CHANGE_WEEKS weeks before that week
    - "sessions": {"finished": how many finished sessions they have,
      "deleted": how many were deleted}, all time
    - "last_session": {"id", "started_at"} of the latest session that
      started, deleted ones left out; None without one
    """
    day = day or timezone.now().date()
    week = get_week_scores(speaker_id, day, trainer)
    sessions = Session.objects.filter(speaker__user_id=speaker_id)
    if trainer is not None:
        sessions = sessions.filter(trainer=trainer)
    counts = sessions.aggregate(
        finished=Count("id", filter=Q(status=Session.Status.FINISHED)),
        deleted=Count("id", filter=Q(status=Session.Status.DELETED)))
    last = (sessions.filter(started_at__isnull=False)
            .exclude(status=Session.Status.DELETED)
            .order_by("-started_at")
            .values("id", "started_at")
            .first())
    # Talks from before this week, for a score the week doesn't have yet.
    before = Talk.objects.filter(
        COUNTED_TALKS, session__speaker__user_id=speaker_id,
        session__started_at__lt=datetime.combine(week["week_start"], time.min, tzinfo=dt_timezone.utc))
    if trainer is not None:
        before = before.filter(session__trainer=trainer)
    scores = {}
    for key, field in (("speech", "full_voice_result__voice_score"),
                       ("stability", "full_stability_result__stability_score")):
        shown = week
        if week[key] is None:
            latest = (before.filter(**{f"{field}__isnull": False})
                      .order_by("-session__started_at")
                      .values_list("session__started_at", flat=True)
                      .first())
            if latest is not None:
                shown = get_week_scores(speaker_id, latest.date(), trainer)
        earlier = get_week_scores(speaker_id, shown["week_start"] - timedelta(weeks=CHANGE_WEEKS), trainer)
        change = None
        if shown[key] is not None and earlier[key] is not None:
            change = shown[key] - earlier[key]
        scores[key] = {
            "score": shown[key],
            "change": change,
            "week_start": shown["week_start"],
            "week_end": shown["week_end"],
            "current": shown is week,
        }
    return {
        "week_start": week["week_start"],
        "week_end": week["week_end"],
        **scores,
        "sessions": counts,
        "last_session": last,
    }


def get_score_trend(speaker_id, day=None, trainer=None) -> dict:
    """How the speaker is doing, for the main screen: their scores of the last
    TREND_WEEKS weeks (the 4 weeks ending on `day`, default today, UTC)
    against the TREND_WEEKS weeks before, from the counted talks.

    - "speech", "stability": {"now", "before", "change"}: the average score
      of each stretch (0 to 100, 1 decimal) and now - before; None where a
      stretch has no score
    - "change": the mean of the changes there are (one measure's alone if
      the other can't be told), None if neither can
    - "status": "improving" when change is at least MEANINGFUL_SCORE_CHANGE,
      "needs_help" when it is at least that much below zero, else
      "stagnating"; None when there is no change to judge
    """
    day = day or timezone.now().date()
    now_begin = datetime.combine(day - timedelta(weeks=TREND_WEEKS) + timedelta(days=1), time.min, tzinfo=dt_timezone.utc)
    before_begin = now_begin - timedelta(weeks=TREND_WEEKS)
    finish = datetime.combine(day + timedelta(days=1), time.min, tzinfo=dt_timezone.utc)
    talks = Talk.objects.filter(
        COUNTED_TALKS, session__speaker__user_id=speaker_id,
        session__started_at__gte=before_begin, session__started_at__lt=finish)
    if trainer is not None:
        talks = talks.filter(session__trainer=trainer)
    in_now = Q(session__started_at__gte=now_begin)
    in_before = Q(session__started_at__lt=now_begin)
    averages = talks.aggregate(
        speech_now=Avg("full_voice_result__voice_score", filter=in_now),
        speech_before=Avg("full_voice_result__voice_score", filter=in_before),
        stability_now=Avg("full_stability_result__stability_score", filter=in_now),
        stability_before=Avg("full_stability_result__stability_score", filter=in_before))
    result = {}
    changes = []
    for key in ("speech", "stability"):
        now, before = averages[f"{key}_now"], averages[f"{key}_before"]
        change = round(now - before, 1) if now is not None and before is not None else None
        if change is not None:
            changes.append(change)
        result[key] = {
            "now": round(now, 1) if now is not None else None,
            "before": round(before, 1) if before is not None else None,
            "change": change,
        }
    change = round(sum(changes) / len(changes), 1) if changes else None
    status = None
    if change is not None:
        if change >= MEANINGFUL_SCORE_CHANGE:
            status = "improving"
        elif change <= -MEANINGFUL_SCORE_CHANGE:
            status = "needs_help"
        else:
            status = "stagnating"
    return {**result, "change": change, "status": status}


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
    talks = Talk.objects.filter(COUNTED_TALKS, session__speaker__user_id=speaker_id)
    sessions = Session.objects.filter(status=Session.Status.FINISHED, speaker__user_id=speaker_id)
    if trainer is not None:
        talks = talks.filter(session__trainer=trainer)
        sessions = sessions.filter(trainer=trainer)

    given = start is not None or end is not None
    end = end or timezone.now().date()
    # The range never reaches back before the first counted talk: a period
    # longer than their history shows only as much as they have.
    first_started = talks.order_by("session__started_at").values_list(
        "session__started_at", flat=True).first()
    first_day = first_started.date() if first_started else end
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
    talks = talks.filter(session__started_at__gte=begin, session__started_at__lt=finish)

    if per == "week":
        weeks = {
            row["week"].date(): row
            # order_by(): without it the talks' own ordering would split the groups.
            for row in talks.annotate(week=TruncWeek("session__started_at"))
            .order_by()
            .values("week")
            .annotate(speech=Avg("full_voice_result__voice_score"),
                      stability=Avg("full_stability_result__stability_score"),
                      talks=Count("id"))
        }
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
                "id": session.id,
                "date": session.started_at,
                "speech": round(session.speech, 1) if session.speech is not None else None,
                "stability": round(session.stability, 1) if session.stability is not None else None,
                "talks": session.talk_count,
            }
            for session in sessions.filter(started_at__gte=begin, started_at__lt=finish)
            .annotate(
                speech=Avg("talks__full_voice_result__voice_score", filter=COUNTED_SESSION_TALKS),
                stability=Avg("talks__full_stability_result__stability_score",
                              filter=COUNTED_SESSION_TALKS),
                talk_count=Count("talks", filter=COUNTED_SESSION_TALKS))
            .order_by("started_at")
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
            averages[name] = talks.filter(
                session__started_at__gte=week_begin,
                session__started_at__lt=week_begin + timedelta(days=7)).aggregate(
                **{key: Avg(f"full_voice_result__{key}") for key in VOICE_MEASURES},
                **{key: Avg(f"full_stability_result__{key}") for key in STABILITY_MEASURES})
        else:
            averages[name] = talks.filter(session_id=point["id"]).aggregate(
                **{key: Avg(f"full_voice_result__{key}") for key in VOICE_MEASURES},
                **{key: Avg(f"full_stability_result__{key}") for key in STABILITY_MEASURES})
    sex = SpeakerProfile.objects.filter(user_id=speaker_id).values_list("sex", flat=True).first()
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
