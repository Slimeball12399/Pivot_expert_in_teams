# Written by hand to match what makemigrations makes for Session.board_mode and Session.board_difficulty

import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0008_fullstabilityresult_max_deviation_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='session',
            name='board_difficulty',
            field=models.PositiveSmallIntegerField(default=1, validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(5)]),
        ),
        migrations.AddField(
            model_name='session',
            name='board_mode',
            field=models.CharField(choices=[('passive', 'Passive'), ('active', 'Active')], default='passive', max_length=8),
        ),
    ]
