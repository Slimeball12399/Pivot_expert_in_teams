import os
from datetime import timedelta
from io import StringIO
from statistics import mean
from unittest import mock

from django.core import mail
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from core.models import (
    FullStabilityResult,
    FullVoiceResult,
    PartialStabilityResult,
    PartialVoiceResult,
    Session,
    Talk,
)

from ..management.commands.seed import SESSIONS, WEEKS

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
            self.assertEqual(User.objects.count(), 3)
            self.assertEqual(Session.objects.count(), sessions)
            self.assertEqual(Talk.objects.count(), talks)

    def test_seeds_sessions_with_talks_and_results(self):
        self.seed()
        now = timezone.now()

        for email in ("male@example.com", "female@example.com"):
            speaker = User.objects.get(email=email).speaker_profile
            sessions = Session.objects.filter(speaker=speaker, trainer=speaker.admin)
            talks = Talk.objects.filter(session__speaker=speaker)
            with self.subTest(f"{email}: the sessions, finished, on different days over the weeks"):
                self.assertEqual(sessions.count(), SESSIONS)
                self.assertEqual(set(sessions.values_list("status", flat=True)), {"FINISHED"})
                days = {started_at.date() for started_at in sessions.values_list("started_at", flat=True)}
                self.assertEqual(len(days), SESSIONS)
                for session in sessions:
                    self.assertGreater(session.started_at, now - timedelta(weeks=WEEKS, days=1))
                    self.assertLess(session.started_at, now)
                    self.assertGreaterEqual(session.ended_at, session.started_at)
                    self.assertLess(session.created_at, session.started_at)
                    self.assertTrue(2 <= session.talks.count() <= 4)

            with self.subTest(f"{email}: every talk completed, with full results and windows"):
                self.assertEqual(set(talks.values_list("status", flat=True)), {"COMPLETED"})
                self.assertEqual(FullVoiceResult.objects.filter(talk__in=talks).count(), talks.count())
                self.assertEqual(FullStabilityResult.objects.filter(talk__in=talks).count(), talks.count())
                for talk in talks:
                    self.assertTrue(talk.partial_voice_results.exists())
                    self.assertTrue(talk.partial_stability_results.exists())

        with self.subTest("scores 0 to 100, the live voice lines -10 to +10"):
            for model, field in [(FullVoiceResult, "voice_score"), (PartialVoiceResult, "voice_score"),
                                 (FullStabilityResult, "stability_score"),
                                 (PartialStabilityResult, "stability_score")]:
                for score in model.objects.values_list(field, flat=True):
                    self.assertTrue(0 <= score <= 100, (model.__name__, score))
            for pace, pitch in PartialVoiceResult.objects.values_list("pace_score", "pitch_variation_score"):
                self.assertTrue(-10 <= pace <= 10 and -10 <= pitch <= 10, (pace, pitch))

        with self.subTest("30 s voice windows every 5 s"):
            windows = list(Talk.objects.first().partial_voice_results.all())
            self.assertEqual(windows[0].window_length, timedelta(seconds=30))
            self.assertEqual(windows[1].start_at - windows[0].start_at, timedelta(seconds=5))

        with self.subTest("speech improves for the male speaker and declines for the female one"):
            for email, improves in [("male@example.com", True), ("female@example.com", False)]:
                scores = list(FullVoiceResult.objects.filter(talk__session__speaker__user__email=email)
                              .order_by("talk__started_at").values_list("voice_score", flat=True))
                first, last = mean(scores[:10]), mean(scores[-10:])
                self.assertEqual(last > first, improves, (email, first, last))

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
