# A device keeps the Wi-Fi it was set up for (required), and when it was last
# online is stored, for while it is offline.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0005_device"),
    ]

    operations = [
        migrations.AlterField(
            model_name="device",
            name="wifi",
            field=models.CharField(max_length=32),
        ),
        migrations.AddField(
            model_name="device",
            name="last_online_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
