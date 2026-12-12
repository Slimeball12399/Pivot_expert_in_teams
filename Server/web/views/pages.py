"""General pages: the home page and the 404 page."""

from datetime import datetime, timedelta, timezone

from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from accounts.models import AdminProfile, User
from core.models import Device, Session


def page_not_found(request, exception):
    """Pivot's 404 page. Used for any unknown URL when DEBUG is off (see handler404)."""
    return render(request, "web/404.html", status=404)


@login_required  # also covered by LoginRequiredMiddleware; kept so the view says it
def home(request):
    """Placeholder home page; also where a login goes without ?next=.

    For now example devices and users, only to show the cards (never saved),
    until the boards and the users' scores exist. The device in session gets
    an example live session with its trainer, where the card reads them
    (device.live_sessions, see device_card.html)."""
    now = datetime.now(timezone.utc)
    devices = [
        Device(name="PV-0142", studio="Studio A", status=Device.Status.READY, wifi="Studio-WiFi",
               calibrated_at=datetime(2026, 9, 25, tzinfo=timezone.utc), last_online_at=now),
        Device(name="PV-0139", studio="Studio B", status=Device.Status.IN_SESSION, wifi="Studio-WiFi",
               calibrated_at=datetime(2026, 9, 22, tzinfo=timezone.utc), last_online_at=now),
        Device(name="PV-0101", studio="Office", status=Device.Status.OFFLINE, wifi="Office-WiFi",
               calibrated_at=datetime(2026, 9, 2, tzinfo=timezone.utc), last_online_at=now - timedelta(days=2)),
    ]
    devices[1].live_sessions = [Session(
        status=Session.Status.LIVE, started_at=now - timedelta(minutes=25),
        trainer=AdminProfile(user=User(first_name="Jonas", last_name="Berg")))]
    speakers = [
        {"name": "Maja Holm", "initials": "MH", "last_session": "25 Sep", "speech": 72, "stability": 64,
         "trend": "Improving", "tone": "success"},
        {"name": "Ahmed Karimi", "initials": "AK", "last_session": "today", "speech": 66, "stability": 58,
         "trend": "Improving", "tone": "success"},
        {"name": "Sofie Lund", "initials": "SL", "last_session": "23 Sep", "speech": 59, "stability": 61,
         "trend": "Needs attention", "tone": "warning"},
        {"name": "Peter Nielsen", "initials": "PN", "last_session": "23 Sep", "speech": 78, "stability": 70,
         "trend": "Improving", "tone": "success"},
        {"name": "Laura Veres", "initials": "LV", "last_session": "22 Sep", "speech": 61, "stability": 52,
         "trend": "Needs attention", "tone": "warning"},
        {"name": "Tobias Bach", "initials": "TB", "last_session": "19 Sep", "speech": 70, "stability": 67,
         "trend": "Improving", "tone": "success"},
        {"name": "Emma Jensen", "initials": "EJ", "last_session": "9 Sep", "speech": 63, "stability": 55,
         "trend": "No session in 2 weeks", "tone": None},
        {"name": "Rasmus M\u00f8rk", "initials": "RM", "last_session": "2 Sep", "speech": 68, "stability": 60,
         "trend": "No session in 2 weeks", "tone": None},
    ]
    return render(request, "web/home.html", {"devices": devices, "speakers": speakers})
