from datetime import timedelta

from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from accounts.tests.utils import make_speaker, make_trainer
from core.models import Session

URL = reverse("web:home")
PASSWORD = "Str0ng-test-pass!"


class HomeViewTests(TestCase):
    """The placeholder home page."""

    def test_home_page(self):
        self.assertEqual(URL, "/")

        with self.subTest("logged out: redirected to the login page"):
            response = self.client.get(URL)
            self.assertRedirects(
                response, f"{reverse(settings.LOGIN_URL)}?next={URL}", fetch_redirect_response=False)

        with self.subTest("logged in: shows the page"):
            # A trainer has an AdminProfile, which the home page reads.
            admin = User.objects.create_superuser(
                "admin@example.com", PASSWORD, first_name="Anna", last_name="Hansen")
            self.client.force_login(admin)
            response = self.client.get(URL)
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "Hello Anna")

    def test_the_devices_row_is_filled_from_the_boards_json(self):
        self.client.force_login(make_trainer("anne@example.com").user)
        response = self.client.get(URL)
        self.assertContains(response, f'data-boards-url="{reverse("web:boards")}"')
        self.assertContains(response, 'id="device-card-template"')

    def test_the_speakers_most_recent_session_first(self):
        trainer = make_trainer("anne@example.com")
        now = timezone.now()
        earlier = make_speaker("earlier@example.com", trainer=trainer, first_name="Earl", last_name="Ier")
        latest = make_speaker("latest@example.com", trainer=trainer, first_name="Lat", last_name="Est")
        never = make_speaker("never@example.com", trainer=trainer, first_name="Nev", last_name="Er")
        for speaker, started in [(earlier, now - timedelta(days=3)), (latest, now - timedelta(hours=1))]:
            Session.objects.create(trainer=trainer, speaker=speaker.speaker_profile,
                                   status=Session.Status.FINISHED, started_at=started)
        # Not started yet: doesn't count as their last session.
        Session.objects.create(trainer=trainer, speaker=never.speaker_profile)
        self.client.force_login(trainer.user)
        speakers = self.client.get(URL).context["speakers"]
        self.assertEqual([speaker["name"] for speaker in speakers], ["Lat Est", "Earl Ier", "Nev Er"])
        self.assertEqual(speakers[0]["initials"], "LE")
        self.assertEqual(speakers[0]["last_session"], "today" if (now - timedelta(hours=1)).date() == now.date()
                         else f"{(now - timedelta(hours=1)).day} {now - timedelta(hours=1):%b}")
        self.assertIsNone(speakers[2]["last_session"])
        with self.subTest("each card links to the speaker's page"):
            self.assertEqual(speakers[0]["url"], reverse("web:user", args=[latest.id]))

    def test_start_opens_the_new_session_dialog(self):
        self.client.force_login(make_trainer("anne@example.com").user)
        response = self.client.get(URL)
        self.assertContains(response, 'id="new-session-open"')
        self.assertContains(response, 'id="new-session-dialog"')
