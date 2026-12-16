import uuid
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.tests.utils import make_speaker, make_trainer
from core.models import (
    FullStabilityResult, FullVoiceResult, PartialStabilityResult, PartialVoiceResult, Session, Talk, TalkPause,
)


class TalkEndpointTests(APITestCase):
    """The HTTP layer. The rules are tested with the talks service."""

    def setUp(self):
        self.trainer = make_trainer("anne@example.com")
        self.speaker = make_speaker("mikkel@example.com", self.trainer)
        session = Session.objects.create(
            trainer=self.trainer, speaker=self.speaker.speaker_profile,
            status=Session.Status.FINISHED)
        self.talk = Talk.objects.create(
            session=session, status=Talk.Status.COMPLETED,
            started_at=timezone.now() - timedelta(minutes=10), duration=timedelta(minutes=4))
        self.url = reverse("api:talk", args=[self.talk.pk])

    def test_a_talk_is_its_summary_and_its_graphs(self):
        FullVoiceResult.objects.create(talk=self.talk, voice_score=72.5, spl_dbfs=-24.0)
        FullStabilityResult.objects.create(talk=self.talk, stability_score=64.0, sway_speed=12.5)

        for label, user in [("the trainer", self.trainer.user), ("the speaker", self.speaker)]:
            with self.subTest(label):
                self.client.force_authenticate(user)
                response = self.client.get(self.url)

                self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
                body = response.json()
                # Only what the talk screen shows: no raw windows, no full results.
                self.assertEqual(set(body), {"id", "number", "status", "started_at", "duration", "voice_score",
                                             "stability_score", "board_mode", "difficulty", "graphs"})
                self.assertEqual(body["id"], str(self.talk.pk))
                self.assertEqual((body["voice_score"], body["stability_score"]), (72.5, 64.0))
                graphs = body["graphs"]
                self.assertEqual((graphs["speech_score"], graphs["stability_score"]), (72, 64))
                self.assertEqual(len(graphs["voice_tiles"]), 4)
                self.assertEqual(len(graphs["stability_tiles"]), 4)

    def test_a_talk_without_results(self):
        self.client.force_authenticate(self.trainer.user)
        body = self.client.get(self.url).json()

        self.assertIsNone(body["voice_score"])
        self.assertIsNone(body["stability_score"])
        graphs = body["graphs"]
        self.assertEqual(graphs["voice_config"]["points"], [])
        self.assertEqual(graphs["stability_config"]["points"], [])
        self.assertEqual([tile["value"] for tile in graphs["voice_tiles"] + graphs["stability_tiles"]], [None] * 8)

    def test_graphs_are_the_webs_with_a_gap_at_the_pause(self):
        started = self.talk.started_at
        for seconds in (10, 40):
            PartialVoiceResult.objects.create(
                talk=self.talk, start_at=started + timedelta(seconds=seconds - 10),
                window_length=timedelta(seconds=10), voice_score=80.0)
        PartialStabilityResult.objects.create(
            talk=self.talk, start_at=started, window_length=timedelta(seconds=5), stability_score=70.0)
        TalkPause.objects.create(talk=self.talk, paused_at=started + timedelta(seconds=20),
                                 resumed_at=started + timedelta(seconds=30))

        self.client.force_authenticate(self.speaker)
        graphs = self.client.get(self.url).json()["graphs"]

        self.assertEqual(graphs["talk"]["number"], 1)
        self.assertEqual(graphs["voice_config"]["points"], [[10.0, 80.0], [20.0, None], [40.0, 80.0]])
        self.assertEqual(graphs["stability_config"]["points"], [[5.0, 70.0], [20.0, None]])
        # Recorded time (4 min) plus the pause (10 s), in seconds.
        self.assertEqual(graphs["talk"]["length"], 250)
        self.assertEqual(len(graphs["voice_tiles"]), 4)

    def test_the_number_counts_discarded_talks(self):
        later = Talk.objects.create(
            session=self.talk.session, status=Talk.Status.COMPLETED,
            started_at=self.talk.started_at + timedelta(minutes=5), duration=timedelta(minutes=1))
        Talk.objects.create(
            session=self.talk.session, status=Talk.Status.DISCARDED,
            started_at=self.talk.started_at - timedelta(minutes=5))
        self.client.force_authenticate(self.trainer.user)
        self.assertEqual(self.client.get(self.url).json()["number"], 2)
        self.assertEqual(self.client.get(reverse("api:talk", args=[later.pk])).json()["number"], 3)

    def test_not_found(self):
        cases = [
            ("not logged in", None, self.url, status.HTTP_401_UNAUTHORIZED),
            ("another trainer", make_trainer("bo@example.com").user, self.url,
             status.HTTP_404_NOT_FOUND),
            ("a talk that doesn't exist", self.trainer.user,
             reverse("api:talk", args=[uuid.uuid4()]), status.HTTP_404_NOT_FOUND),
        ]
        for label, user, url, expected in cases:
            with self.subTest(label):
                self.client.force_authenticate(user)
                response = self.client.get(url)
                self.assertEqual(response.status_code, expected)
                if expected == status.HTTP_404_NOT_FOUND:
                    self.assertEqual(response.json()["code"], "talk_not_yours")

    def test_delete_discards(self):
        with self.subTest("a speaker: 403"):
            self.client.force_authenticate(self.speaker)
            self.assertEqual(self.client.delete(self.url).status_code, status.HTTP_403_FORBIDDEN)
        with self.subTest("another trainer: 404"):
            self.client.force_authenticate(make_trainer("bo@example.com").user)
            self.assertEqual(self.client.delete(self.url).status_code, status.HTTP_404_NOT_FOUND)

        self.client.force_authenticate(self.trainer.user)
        response = self.client.delete(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        self.assertEqual(response.json()["status"], "DISCARDED")
        self.talk.refresh_from_db()
        self.assertEqual(self.talk.status, Talk.Status.DISCARDED)

        with self.subTest("discarding again: 409"):
            response = self.client.delete(self.url)
            self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
            self.assertEqual(response.json()["code"], "invalid_transition")

        with self.subTest("a talk still processing: 409, wait for its result"):
            Talk.objects.filter(pk=self.talk.pk).update(status=Talk.Status.PROCESSING)
            response = self.client.delete(self.url)
            self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
            self.assertEqual(response.json()["code"], "invalid_transition")

        with self.subTest("a talk going on: 409, end it first"):
            Talk.objects.filter(pk=self.talk.pk).update(status=Talk.Status.RECORDING)
            response = self.client.delete(self.url)
            self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
            self.assertEqual(response.json()["code"], "invalid_transition")
            self.talk.refresh_from_db()
            self.assertEqual(self.talk.status, Talk.Status.RECORDING)
