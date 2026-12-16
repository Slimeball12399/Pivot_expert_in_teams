# Written by hand to match what makemigrations makes for moving the difficulty from Session to Talk

import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0009_session_board_difficulty_session_board_mode'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='session',
            name='board_difficulty',
        ),
        migrations.AddField(
            model_name='talk',
            name='difficulty',
            field=models.PositiveSmallIntegerField(default=1, validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(5)]),
        ),
    ]
