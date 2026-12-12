# The board a session runs on (optional: sessions without a board, and the
# history kept when a board is deleted).

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0006_alter_device_wifi_device_last_online_at"),
    ]

    operations = [
        migrations.AddField(
            model_name="session",
            name="device",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name="sessions", to="core.device"),
        ),
    ]
