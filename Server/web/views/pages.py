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

    For now three example devices, one per status, only to show the device
    card (never saved), until the boards exist. The one in session gets an
    example live session with its trainer, where the card reads them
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
    return render(request, "web/home.html", {"devices": devices})
