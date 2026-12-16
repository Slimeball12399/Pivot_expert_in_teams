# Written by hand to match what makemigrations makes for moving the mode from the session to each talk

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0010_remove_session_board_difficulty_talk_difficulty'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='session',
            name='board_mode',
        ),
        migrations.AddField(
            model_name='talk',
            name='board_mode',
            field=models.CharField(choices=[('passive', 'Passive'), ('active', 'Active')], default='passive', max_length=8),
        ),
    ]
