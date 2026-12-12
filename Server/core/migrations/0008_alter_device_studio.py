# A board's studio is required.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0007_session_device"),
    ]

    operations = [
        migrations.AlterField(
            model_name="device",
            name="studio",
            field=models.CharField(max_length=100),
        ),
    ]
