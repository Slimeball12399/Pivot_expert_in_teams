"""The progress data service: the queries behind the speakers' scores over
the last weeks, one fetch for one or many speakers, which ProgressService then
calculates over. Reads only; nothing is saved here and nothing is calculated
beyond the sums.

Only talks that count are used: in finished sessions, not discarded. Their
scores are those of their full voice and full stability results. A talk
belongs to the week (Monday to Sunday, in UTC) its session started in.

`trainer` (an AdminProfile) keeps it to that trainer's sessions; None takes
all of a speaker's sessions, as for the speaker themselves. The caller has
already checked the user may see the speakers.
"""
from datetime import datetime, time, timedelta, timezone as dt_timezone

from django.db.models import Avg, Count, Max, Q, Sum
from django.db.models.functions import TruncWeek

from accounts.models import SpeakerProfile
from core.models import FullStabilityResult, FullVoiceResult, Session, Talk
from core.services.ScoresService import RANGES

# The talks that count, for Talk queries.
COUNTED_TALKS = Q(session__status=Session.Status.FINISHED) & ~Q(status=Talk.Status.DISCARDED)
# The same from a Session, for its talks.
COUNTED_SESSION_TALKS = ~Q(talks__status=Talk.Status.DISCARDED)

# The detailed measures, in the order of the ranges files: the ones that are
# scored.
VOICE_MEASURES = [key for key in RANGES if hasattr(FullVoiceResult, key)]
STABILITY_MEASURES = [key for key in RANGES if hasattr(FullStabilityResult, key)]


def fetch_speakers_data(speaker_ids, day, weeks_back, trainer=None) -> dict:
    """The data of many speakers at once, two queries however many there are,
    for ProgressService.calculate_summaries to run through. `day` is a date
    (UTC), `weeks_back` how many weeks before its week are fetched. Returns:

    - "week_start": the Monday of `day`'s week
    - "weeks": {speaker id: {Monday: {"speech_sum", "speech_n", "stability_sum",
      "stability_n"}}}: for each week that has counted talks, from
      `weeks_back` weeks before `day`'s week up to it, the sum and the number
      of their talks' voice_score and stability_score (so weeks can be
      averaged over their talks)
    - "counts": {speaker id: {"finished", "deleted", "last_started"}}: their
      sessions, all time, and when the latest one that started did (deleted
      ones left out); None without one
    Keys are str(speaker id).
    """
    speaker_ids = list(speaker_ids)
    week_start = day - timedelta(days=day.weekday())
    begin = datetime.combine(week_start - timedelta(weeks=weeks_back), time.min, tzinfo=dt_timezone.utc)
    finish = datetime.combine(week_start + timedelta(days=7), time.min, tzinfo=dt_timezone.utc)
    talks = Talk.objects.filter(COUNTED_TALKS, session__speaker__user_id__in=speaker_ids,
                                session__started_at__gte=begin, session__started_at__lt=finish)
    sessions = Session.objects.filter(speaker__user_id__in=speaker_ids)
    if trainer is not None:
        talks = talks.filter(session__trainer=trainer)
        sessions = sessions.filter(trainer=trainer)

    # order_by() on each grouped query: without it the models' own ordering
    # would split the groups.
    weeks = {str(speaker_id): {} for speaker_id in speaker_ids}
    for row in (talks.annotate(week=TruncWeek("session__started_at", tzinfo=dt_timezone.utc))
                .order_by()
                .values("session__speaker__user_id", "week")
                .annotate(speech_sum=Sum("full_voice_result__voice_score"),
                          speech_n=Count("full_voice_result__voice_score"),
                          stability_sum=Sum("full_stability_result__stability_score"),
                          stability_n=Count("full_stability_result__stability_score"))):
        weeks[str(row["session__speaker__user_id"])][row["week"].date()] = row
    counts = {str(row["speaker__user_id"]): row for row in sessions.order_by()
              .values("speaker__user_id")
              .annotate(finished=Count("id", filter=Q(status=Session.Status.FINISHED)),
                        deleted=Count("id", filter=Q(status=Session.Status.DELETED)),
                        last_started=Max("started_at", filter=~Q(status=Session.Status.DELETED)))}
    return {"week_start": week_start, "weeks": weeks, "counts": counts}


def fetch_first_talk_day(speaker_id, trainer=None):
    """The date (UTC) of the speaker's first counted talk, None without one."""
    talks = Talk.objects.filter(COUNTED_TALKS, session__speaker__user_id=speaker_id)
    if trainer is not None:
        talks = talks.filter(session__trainer=trainer)
    started = talks.order_by("session__started_at").values_list("session__started_at", flat=True).first()
    return started.date() if started else None


def fetch_progress_points(speaker_id, per, begin, finish, trainer=None) -> list:
    """The speaker's scores in the range from `begin` up to `finish` (datetimes,
    UTC), unrounded. Per "week": a row for every week that has counted talks,
    {"week" (its Monday), "speech", "stability", "talks"}: the averages over
    all their talks. Otherwise per session: a row for every finished session
    that started in the range, oldest first, {"id", "date" (when it started),
    "speech", "stability", "talks"}: the averages over its counted talks."""
    if per == "week":
        talks = Talk.objects.filter(COUNTED_TALKS, session__speaker__user_id=speaker_id,
                                    session__started_at__gte=begin, session__started_at__lt=finish)
        if trainer is not None:
            talks = talks.filter(session__trainer=trainer)
        # order_by(): without it the talks' own ordering would split the groups.
        return [
            {"week": row["week"].date(), "speech": row["speech"], "stability": row["stability"],
             "talks": row["talks"]}
            for row in talks.annotate(week=TruncWeek("session__started_at", tzinfo=dt_timezone.utc))
            .order_by()
            .values("week")
            .annotate(speech=Avg("full_voice_result__voice_score"),
                      stability=Avg("full_stability_result__stability_score"),
                      talks=Count("id"))
        ]
    sessions = Session.objects.filter(status=Session.Status.FINISHED, speaker__user_id=speaker_id,
                                      started_at__gte=begin, started_at__lt=finish)
    if trainer is not None:
        sessions = sessions.filter(trainer=trainer)
    return [
        {"id": session.id, "date": session.started_at, "speech": session.speech,
         "stability": session.stability, "talks": session.talk_count}
        for session in sessions.annotate(
            speech=Avg("talks__full_voice_result__voice_score", filter=COUNTED_SESSION_TALKS),
            stability=Avg("talks__full_stability_result__stability_score", filter=COUNTED_SESSION_TALKS),
            talk_count=Count("talks", filter=COUNTED_SESSION_TALKS))
        .order_by("started_at")
    ]


def fetch_measure_averages(speaker_id, begin=None, finish=None, session_id=None, trainer=None) -> dict:
    """The average of every detailed measure (VOICE_MEASURES and
    STABILITY_MEASURES, by field name) over the speaker's counted talks that
    started from `begin` up to `finish` (datetimes, UTC), or in the session
    `session_id`."""
    talks = Talk.objects.filter(COUNTED_TALKS, session__speaker__user_id=speaker_id)
    if trainer is not None:
        talks = talks.filter(session__trainer=trainer)
    if session_id is not None:
        talks = talks.filter(session_id=session_id)
    else:
        talks = talks.filter(session__started_at__gte=begin, session__started_at__lt=finish)
    return talks.aggregate(
        **{key: Avg(f"full_voice_result__{key}") for key in VOICE_MEASURES},
        **{key: Avg(f"full_stability_result__{key}") for key in STABILITY_MEASURES})


def fetch_speaker_sex(speaker_id):
    """The speaker's sex as stored (SpeakerProfile.sex), None without one."""
    return SpeakerProfile.objects.filter(user_id=speaker_id).values_list("sex", flat=True).first()
