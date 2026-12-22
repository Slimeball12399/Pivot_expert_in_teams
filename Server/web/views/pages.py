"""General pages: the home page and the 404 page."""

from django.contrib.auth.decorators import login_required
from django.db.models import F, OuterRef, Subquery
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from accounts.services.invites import get_users
from core.models import Session
from core.services.ProgressService import get_speakers_summary

# How many speakers the home page's Users row shows.
HOME_SPEAKERS = 8
# The user cards' trend badges, by the trend's status (ProgressService): (text, badge tone).
# No status (nothing to compare): no badge.
TRENDS = {
    "improving": ("Improving", "success"),
    "stagnating": ("Stagnating", "warning"),
    "needs_help": ("Needs help", "error"),
}


def page_not_found(request, exception):
    """Pivot's 404 page. Used for any unknown URL when DEBUG is off (see handler404)."""
    return render(request, "web/404.html", status=404)


@login_required  # also covered by LoginRequiredMiddleware; kept so the view says it
def home(request):
    """The home page; also where a login goes without ?next=.

    The Devices row is filled by the page's script from the boards JSON.
    The Users row: a trainer's speakers (HOME_SPEAKERS of them), the one
    whose last session with them started most recently first, then those
    without a session, newest first. Their scores and trend are the ones of
    the Users table (get_speakers_summary)."""
    speakers = []
    if request.user.role == User.Role.ADMIN:
        trainer = request.user.admin_profile
        last_started = (Session.objects
                        .filter(trainer=trainer, speaker__user_id=OuterRef("id"), started_at__isnull=False)
                        .order_by("-started_at")
                        .values("started_at")[:1])
        rows = list(get_users(trainer, "speakers")
                    .annotate(last_session_at=Subquery(last_started))
                    .order_by(F("last_session_at").desc(nulls_last=True), "-since")[:HOME_SPEAKERS])
        speaker_ids = [row.id for row in rows]
        summaries = get_speakers_summary(speaker_ids, trainer=trainer)
        today = timezone.now().date()  # UTC, as the session times
        for row in rows:
            name = f"{row.first_name or ''} {row.last_name or ''}".strip() or row.email
            last = row.last_session_at
            overview = summaries[row.id]["overview"]
            trend, tone = TRENDS.get(summaries[row.id]["trend"]["status"], (None, None))
            speakers.append({
                "name": name,
                "initials": ((row.first_name or "")[:1] + (row.last_name or "")[:1]).upper() or row.email[:1].upper(),
                "last_session": None if last is None else "today" if last.date() == today else f"{last.day} {last:%b}",
                "speech": overview["speech"]["score"],
                "stability": overview["stability"]["score"],
                "trend": trend,
                "tone": tone,
                # The card links to the speaker's page.
                "url": reverse("web:user", args=[row.id]),
            })
    return render(request, "web/home.html", {"speakers": speakers})
