"""General pages: the home page and the 404 page."""

import random

from django.contrib.auth.decorators import login_required
from django.db.models import F, OuterRef, Subquery
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from accounts.services.invites import get_users
from core.models import Session

# How many speakers the home page's Users row shows.
HOME_SPEAKERS = 8
# The user cards' trend badges, picked at random for now: (text, badge tone).
TRENDS = [("Improving", "success"), ("Steady", "warning"), ("Needs attention", "error")]


def page_not_found(request, exception):
    """Pivot's 404 page. Used for any unknown URL when DEBUG is off (see handler404)."""
    return render(request, "web/404.html", status=404)


@login_required  # also covered by LoginRequiredMiddleware; kept so the view says it
def home(request):
    """The home page; also where a login goes without ?next=.

    The Devices row is filled by the page's script from the boards JSON.
    The Users row: a trainer's speakers (HOME_SPEAKERS of them), the one
    whose last session with them started most recently first, then those
    without a session, newest first. Their speech and stability scores and
    their trend are random for now, until they are worked out."""
    speakers = []
    if request.user.role == User.Role.ADMIN:
        trainer = request.user.admin_profile
        last_started = (Session.objects
                        .filter(trainer=trainer, speaker__user_id=OuterRef("id"), started_at__isnull=False)
                        .order_by("-started_at")
                        .values("started_at")[:1])
        rows = (get_users(trainer, "speakers")
                .annotate(last_session_at=Subquery(last_started))
                .order_by(F("last_session_at").desc(nulls_last=True), "-since")[:HOME_SPEAKERS])
        today = timezone.now().date()  # UTC, as the session times
        for row in rows:
            name = f"{row.first_name or ''} {row.last_name or ''}".strip() or row.email
            last = row.last_session_at
            trend, tone = random.choice(TRENDS)
            speakers.append({
                "name": name,
                "initials": ((row.first_name or "")[:1] + (row.last_name or "")[:1]).upper() or row.email[:1].upper(),
                "last_session": None if last is None else "today" if last.date() == today else f"{last.day} {last:%b}",
                "speech": random.randint(40, 90),
                "stability": random.randint(40, 90),
                "trend": trend,
                "tone": tone,
                # The card links to the speaker's page.
                "url": reverse("web:user", args=[row.id]),
            })
    return render(request, "web/home.html", {"speakers": speakers})
