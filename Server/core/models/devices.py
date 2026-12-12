from django.db import models

from .core import UUIDModel


class Device(UUIDModel):
    """A Pivot board. Added and set up in the mobile app (not built yet); the
    web app shows them, e.g. as cards on the home page
    (web/components/device_card.html)."""

    class Status(models.TextChoices):
        READY = "READY", "Ready"
        IN_SESSION = "IN_SESSION", "In session"
        OFFLINE = "OFFLINE", "Offline"

    # The name on the board, e.g. "PV-0142".
    name = models.CharField(max_length=50, unique=True)
    # Where it is, e.g. "Studio A".
    studio = models.CharField(max_length=100)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OFFLINE)
    # The Wi-Fi network it was set up for (a network name is at most 32 bytes).
    # It keeps it while offline.
    wifi = models.CharField(max_length=32)
    # When it was last calibrated (UTC); null until the first calibration.
    calibrated_at = models.DateTimeField(null=True, blank=True)
    # When it was last online (UTC), shown while it is offline; null if it
    # has never been online.
    last_online_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.get_status_display()})"
