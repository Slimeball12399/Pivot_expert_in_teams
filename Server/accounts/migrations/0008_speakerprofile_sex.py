# The speaker's sex (male or female): picks the voice scoring bands and goes
# to the voice analysis tool. Every speaker so far was scored as a man, so the
# existing ones start as male.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0007_trainer_user_view_user_id"),
    ]

    operations = [
        migrations.AddField(
            model_name="speakerprofile",
            name="sex",
            field=models.CharField(
                choices=[("male", "Male"), ("female", "Female")], default="male", max_length=6),
            preserve_default=False,
        ),
    ]
