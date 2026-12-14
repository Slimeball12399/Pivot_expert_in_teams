import os
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.core import mail
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from core.models import FullVoiceResult, PartialVoiceResult, Session, Talk

from ..management.commands.seed import DEMO_SPEAKERS

ENV = {
    "SEED_ADMIN_EMAIL": "trainer@example.com",
    "SEED_MALE_SPEAKER_EMAIL": "male@example.com",
    "SEED_FEMALE_SPEAKER_EMAIL": "female@example.com",
    "SEED_PASSWORD": "Str0ng-test-pass!",
}


@override_settings(DEBUG=True)
class SeedCommandTests(TestCase):
    """python manage.py seed."""

    def seed(self, **env):
        with mock.patch.dict(os.environ, {**ENV, **env}), \
                self.captureOnCommitCallbacks(execute=True):
            call_command("seed", stdout=StringIO())

    def test_seeds_a_trainer_and_two_speakers(self):
        self.seed()
        trainer = User.objects.get(email="trainer@example.com")
        male = User.objects.get(email="male@example.com")
        female = User.objects.get(email="female@example.com")

        with self.subTest("the trainer: an admin, verified, with the password"):
            self.assertEqual(trainer.role, User.Role.ADMIN)
            self.assertIsNotNone(trainer.email_verified_at)
            self.assertTrue(trainer.check_password(ENV["SEED_PASSWORD"]))

        with self.subTest("the speakers: one of each sex, verified, linked to the trainer"):
            for user, sex in [(male, "male"), (female, "female")]:
                self.assertEqual(user.role, User.Role.SPEAKER)
                self.assertEqual(user.speaker_profile.sex, sex)
                self.assertEqual(user.get_full_name(), f"{sex.capitalize()} Speaker")
                self.assertIsNotNone(user.email_verified_at)
                self.assertTrue(user.check_password(ENV["SEED_PASSWORD"]))
                self.assertEqual(user.speaker_profile.admin, trainer.admin_profile)

        with self.subTest("no emails: no invites, no verification codes"):
            self.assertEqual(mail.outbox, [])

        with self.subTest("running it again changes nothing"):
            sessions, talks = Session.objects.count(), Talk.objects.count()
            self.seed()
            self.assertEqual(User.objects.count(), 3 + len(DEMO_SPEAKERS))
            self.assertEqual(Session.objects.count(), sessions)
            self.assertEqual(Talk.objects.count(), talks)

    def test_seeds_sessions_with_talks_and_results(self):
        self.seed()
        speaker = User.objects.get(email="male@example.com").speaker_profile

        with self.subTest("four sessions of each speaker with their trainer, none live"):
            female = User.objects.get(email="female@example.com").speaker_profile
            self.assertEqual(Session.objects.filter(speaker=female, trainer=female.admin).count(), 4)
            sessions = Session.objects.filter(speaker=speaker, trainer=speaker.admin)
            self.assertEqual(
                sorted(sessions.values_list("status", flat=True)),
                sorted(["FINISHED", "FINISHED", "CANCELLED", "NOT_STARTED"]))

        with self.subTest("talks in several statuses; only completed ones have results"):
            self.assertEqual(
                sorted(Talk.objects.filter(session__speaker=speaker).values_list("status", flat=True)),
                sorted(["COMPLETED", "COMPLETED", "COMPLETED", "DISCARDED", "FAILED"]))
            self.assertEqual(
                set(FullVoiceResult.objects.values_list("talk__status", flat=True)), {"COMPLETED"})
            self.assertEqual(
                set(PartialVoiceResult.objects.values_list("talk__status", flat=True)), {"COMPLETED"})

        with self.subTest("full scores 0 to 100, window scores -10 to +10"):
            for score in FullVoiceResult.objects.values_list("voice_score", flat=True):
                self.assertTrue(0 <= score <= 100, score)
            for score in PartialVoiceResult.objects.values_list("voice_score", flat=True):
                self.assertTrue(-10 <= score <= 10, score)

        with self.subTest("30 s windows every 5 s that never span the pause"):
            paused = Talk.objects.get(session__speaker=speaker, pauses__isnull=False)
            pause = paused.pauses.get()
            windows = list(paused.partial_voice_results.all())
            # 180 recorded seconds split at 90: 13 windows before the pause, 13 after.
            self.assertEqual(len(windows), 26)
            for window in windows:
                self.assertEqual(window.window_length, timedelta(seconds=30))
                window_end = window.start_at + window.window_length
                self.assertTrue(window_end <= pause.paused_at or window.start_at >= pause.resumed_at)
            self.assertEqual(windows[1].start_at - windows[0].start_at, timedelta(seconds=5))

    def test_seeds_demo_speakers_with_sessions_in_every_tab(self):
        self.seed()
        trainer = User.objects.get(email="trainer@example.com").admin_profile
        demos = User.objects.filter(email__in=[email for _, _, email in DEMO_SPEAKERS])
        demo_sessions = Session.objects.filter(speaker__user__in=demos)

        with self.subTest("six verified speakers with names, linked to the trainer"):
            self.assertEqual(
                sorted(demos.values_list("first_name", "last_name", "email")),
                sorted(DEMO_SPEAKERS))
            for user in demos:
                self.assertIsNotNone(user.email_verified_at)
                self.assertEqual(user.speaker_profile.admin, trainer)

        with self.subTest("plenty upcoming, all in the future or unscheduled"):
            upcoming = demo_sessions.filter(status=Session.Status.NOT_STARTED)
            self.assertGreaterEqual(upcoming.count(), 2 * len(DEMO_SPEAKERS))
            now = timezone.now()
            for scheduled_at in upcoming.exclude(scheduled_at=None).values_list("scheduled_at", flat=True):
                self.assertGreater(scheduled_at, now)

        with self.subTest("finished, cancelled and aborted ones too; none live"):
            statuses = set(demo_sessions.values_list("status", flat=True))
            self.assertTrue({"FINISHED", "CANCELLED", "ABORTED"} <= statuses, statuses)
            self.assertFalse(Session.objects.filter(status=Session.Status.LIVE).exists())

        with self.subTest("finished and aborted ones have talks and end after they start"):
            for session in demo_sessions.filter(status__in=["FINISHED", "ABORTED"]):
                self.assertTrue(session.talks.exists())
                self.assertGreaterEqual(session.ended_at, session.started_at)
            for session in demo_sessions.filter(status="ABORTED"):
                self.assertTrue(session.talks.filter(status=Talk.Status.FAILED).exists())

    def test_rejects(self):
        cases = [
            ("a missing value", {"SEED_PASSWORD": ""}, "SEED_PASSWORD"),
            ("a weak password", {"SEED_PASSWORD": "123"}, "password"),
        ]
        for label, env, message in cases:
            with self.subTest(label):
                with self.assertRaisesMessage(CommandError, message):
                    self.seed(**env)
                self.assertFalse(User.objects.exists())

        with self.subTest("DEBUG off"), override_settings(DEBUG=False):
            with self.assertRaisesMessage(CommandError, "DJANGO_DEBUG=True"):
                self.seed()
