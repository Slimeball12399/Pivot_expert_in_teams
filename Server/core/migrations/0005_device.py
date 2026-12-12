# The Pivot boards (core/models/devices.py).

import uuid

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0004_alter_session_status"),
    ]

    operations = [
        migrations.CreateModel(
            name="Device",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=50, unique=True)),
                ("studio", models.CharField(blank=True, max_length=100)),
                ("status", models.CharField(
                    choices=[("READY", "Ready"), ("IN_SESSION", "In session"), ("OFFLINE", "Offline")],
                    default="OFFLINE", max_length=16)),
                ("wifi", models.CharField(blank=True, max_length=32)),
                ("calibrated_at", models.DateTimeField(blank=True, null=True)),
            ],
            options={
                "ordering": ["name"],
            },
        ),
    ]
