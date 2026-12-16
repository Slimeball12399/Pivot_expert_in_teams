import uuid
from datetime import timedelta

from unittest.mock import patch

from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.tests.utils import make_speaker, make_trainer
from core.models import Board, FullStabilityResult, FullVoiceResult, Session, Talk
from live.client import LIVE_UNAVAILABLE, LiveError
from live.models import Connection

LIST_URL = reverse("api:sessions")


class SessionEndpointTests(APITestCase):
    """The HTTP layer. The rules are tested with the sessions service."""

    def setUp(self):
        self.trainer = make_trainer("anne@example.com")
        self.speaker = make_speaker("mikkel@example.com", self.trainer)
        self.session = Session.objects.create(
            trainer=self.trainer, speaker=self.speaker.speaker_profile)
        self.url = reverse("api:session", args=[self.session.pk])

    def test_roles(self):
        with self.subTest("not logged in: 401"):
            self.assertEqual(self.client.get(LIST_URL).status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.force_authenticate(self.speaker)
        requests = [
            ("post", LIST_URL, {"speaker_id": str(self.speaker.pk)}),
            ("patch", self.url, {"display": "BOTH"}),
            ("delete", self.url, None),
        ]
        for method, url, body in requests:
            with self.subTest(f"a speaker can't {method}: 403"):
                response = getattr(self.client, method)(url, body, format="json")
                self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.session.refresh_from_db()
        self.assertEqual(self.session.status, Session.Status.NOT_STARTED)

    def test_create(self):
        self.client.force_authenticate(self.trainer.user)
        response = self.client.post(LIST_URL, {
            "speaker_id": str(self.speaker.pk), "display": "BOTH",
        }, format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.content)
        body = response.json()
        self.assertEqual(set(body), {
            "id", "status", "speaker", "trainer", "display", "scheduled_at",
            "started_at", "ended_at", "voice_score", "stability_score", "board"})
        self.assertEqual(body["status"], "NOT_STARTED")
        self.assertEqual(body["display"], "BOTH")
        self.assertEqual(body["speaker"]["id"], str(self.speaker.pk))

        with self.subTest("someone else's speaker: 400 with a code"):
            other = make_speaker("lars@example.com", make_trainer("bo@example.com"))
            response = self.client.post(
                LIST_URL, {"speaker_id": str(other.pk)}, format="json")
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertEqual(response.json()["code"], "speaker_not_yours")

        with self.subTest("no speaker_id: 400 on the field"):
            response = self.client.post(LIST_URL, {}, format="json")
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn("speaker_id", response.json())

    def test_list(self):
        Session.objects.create(
            trainer=self.trainer, speaker=self.speaker.speaker_profile,
            status=Session.Status.FINISHED)
        for label, user in [("the trainer", self.trainer.user), ("the speaker", self.speaker)]:
            with self.subTest(label):
                self.client.force_authenticate(user)
                self.assertEqual(len(self.client.get(LIST_URL).json()), 2)
                [item] = self.client.get(LIST_URL, {"status": "NOT_STARTED"}).json()
                self.assertEqual(item["id"], str(self.session.pk))

    def test_detail_has_the_talks(self):
        now = timezone.now()
        talk = Talk.objects.create(
            session=self.session, status=Talk.Status.COMPLETED,
            started_at=now - timedelta(minutes=10), duration=timedelta(minutes=4))
        FullVoiceResult.objects.create(talk=talk, voice_score=72.5)
        FullStabilityResult.objects.create(talk=talk, stability_score=64.0)
        Talk.objects.create(session=self.session, status=Talk.Status.PROCESSING,
                            started_at=now - timedelta(minutes=5))

        self.client.force_authenticate(self.speaker)
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        talks = response.json()["talks"]
        self.assertEqual([t["voice_score"] for t in talks], [72.5, None])
        self.assertEqual([t["stability_score"] for t in talks], [64.0, None])
        self.assertEqual(set(talks[0]), {"id", "number", "status", "started_at", "duration", "voice_score",
                                         "stability_score", "board_mode", "difficulty"})
        self.assertEqual([t["number"] for t in talks], [1, 2])
        with self.subTest("the session's own averages"):
            body = response.json()
            self.assertEqual((body["voice_score"], body["stability_score"]), (72.5, 64.0))

        with self.subTest("someone else's session: 404"):
            self.client.force_authenticate(make_trainer("bo@example.com").user)
            response = self.client.get(self.url)
            self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
            self.assertEqual(response.json()["code"], "session_not_yours")
        with self.subTest("a session that doesn't exist: 404"):
            self.client.force_authenticate(self.trainer.user)
            response = self.client.get(reverse("api:session", args=[uuid.uuid4()]))
            self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_board_is_null_until_assigned_then_short(self):
        for label, user in [("the trainer", self.trainer.user), ("the speaker", self.speaker)]:
            with self.subTest(f"{label}: no board yet"):
                self.client.force_authenticate(user)
                self.assertIsNone(self.client.get(self.url).json()["board"])
                self.assertIsNone(self.client.get(LIST_URL).json()[0]["board"])

        board = Board.objects.create(id=101, token="a" * 64, name="PV-0101", studio="Studio A",
                                     wifi="secret-net", firmware_version=512)
        Session.objects.filter(pk=self.session.pk).update(board=board)
        expected = {"id": 101, "name": "PV-0101", "studio": "Studio A"}
        for label, user in [("the trainer", self.trainer.user), ("the speaker", self.speaker)]:
            with self.subTest(f"{label}: the board, with nothing of the admin's"):
                self.client.force_authenticate(user)
                self.assertEqual(self.client.get(self.url).json()["board"], expected)
                self.assertEqual(self.client.get(LIST_URL).json()[0]["board"], expected)

    def test_update(self):
        self.client.force_authenticate(self.trainer.user)
        response = self.client.patch(self.url, {"display": "MOBILE"}, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        self.assertEqual(response.json()["display"], "MOBILE")
        self.session.refresh_from_db()
        self.assertEqual(self.session.display, Session.Display.MOBILE)

        with self.subTest("a started session: 409"):
            Session.objects.filter(pk=self.session.pk).update(
                status=Session.Status.LIVE, started_at=timezone.now())
            response = self.client.patch(self.url, {"display": "WEB"}, format="json")
            self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
            self.assertEqual(response.json()["code"], "invalid_transition")

    def test_delete_cancels(self):
        self.client.force_authenticate(self.trainer.user)
        response = self.client.delete(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        self.assertEqual(response.json()["status"], "CANCELLED")
        self.assertTrue(Session.objects.filter(pk=self.session.pk).exists())

        with self.subTest("cancelling again: 409"):
            response = self.client.delete(self.url)
            self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)


class SessionScoresTests(APITestCase):
    """The average scores on a session in the list: from its talks without the
    discarded ones, null while none has a result."""

    def test_list_has_the_averages(self):
        trainer = make_trainer("anne@example.com")
        speaker = make_speaker("mikkel@example.com", trainer)
        session = Session.objects.create(
            trainer=trainer, speaker=speaker.speaker_profile, status=Session.Status.FINISHED)
        now = timezone.now()
        for score, status_ in [(60, Talk.Status.COMPLETED), (80, Talk.Status.COMPLETED), (10, Talk.Status.DISCARDED)]:
            talk = Talk.objects.create(session=session, status=status_, started_at=now - timedelta(minutes=score))
            FullStabilityResult.objects.create(talk=talk, stability_score=score)
        empty = Session.objects.create(trainer=trainer, speaker=speaker.speaker_profile)

        self.client.force_authenticate(speaker)
        scores = {item["id"]: (item["voice_score"], item["stability_score"])
                  for item in self.client.get(LIST_URL).json()}
        self.assertEqual(scores[str(session.pk)], (None, 70.0))
        self.assertEqual(scores[str(empty.pk)], (None, None))


OFFER = {"sdp": "v=0\r\n", "ice_servers": [{"urls": "stun:stun.example.com:3478"}],
         "ice_transport_policy": "all"}


class SessionJoinEndpointTests(APITestCase):
    """The HTTP layer of a speaker's phone joining the live feedback: the offer
    (join/) and the answer (join/answer/). The live process is replaced by a
    mock; the connection itself is tested in live/tests."""

    def setUp(self):
        self.trainer = make_trainer("anne@example.com")
        self.speaker = make_speaker("mikkel@example.com", self.trainer)
        self.session = Session.objects.create(
            trainer=self.trainer, speaker=self.speaker.speaker_profile, status=Session.Status.LIVE,
            started_at=timezone.now(), display=Session.Display.BOTH)
        self.join_url = reverse("api:session-join", args=[self.session.pk])
        self.answer_url = reverse("api:session-join-answer", args=[self.session.pk])
        client = patch("api.views.sessions.LiveClient")
        self.live = client.start().return_value
        self.addCleanup(client.stop)
        self.live.offer.return_value = OFFER
        self.client.force_authenticate(self.speaker)

    def test_roles(self):
        self.client.force_authenticate(None)
        for url in (self.join_url, self.answer_url):
            with self.subTest(f"not logged in: 401 {url}"):
                self.assertEqual(self.client.post(url, {"sdp": "x"}, format="json").status_code,
                                 status.HTTP_401_UNAUTHORIZED)
        self.client.force_authenticate(self.trainer.user)
        for url in (self.join_url, self.answer_url):
            with self.subTest(f"a trainer can't join: 403 {url}"):
                self.assertEqual(self.client.post(url, {"sdp": "x"}, format="json").status_code,
                                 status.HTTP_403_FORBIDDEN)
        self.live.offer.assert_not_called()
        self.live.answer.assert_not_called()

    def test_join_gives_the_offer(self):
        response = self.client.post(self.join_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        self.assertEqual(response.json(), OFFER)
        self.live.offer.assert_called_once_with(
            self.session.pk, self.speaker.pk, Connection.Kind.SPEAKER_FEEDBACK)

        with self.subTest("a phone-only session too"):
            Session.objects.filter(pk=self.session.pk).update(display=Session.Display.MOBILE)
            self.assertEqual(self.client.post(self.join_url).status_code, status.HTTP_200_OK)

    def test_only_a_live_session_shown_on_the_phone(self):
        cases = [
            ("display is browser only: 403", {"display": Session.Display.WEB}, 403, "streaming_not_allowed"),
            ("not started: 409", {"status": Session.Status.NOT_STARTED}, 409, "session_not_live"),
            ("finished: 409", {"status": Session.Status.FINISHED}, 409, "session_not_live"),
            ("cancelled: 409", {"status": Session.Status.CANCELLED}, 409, "session_not_live"),
        ]
        for label, changes, expected_status, code in cases:
            Session.objects.filter(pk=self.session.pk).update(
                **{"status": Session.Status.LIVE, "display": Session.Display.BOTH, **changes})
            for url, body in ((self.join_url, None), (self.answer_url, {"sdp": "v=0\r\n"})):
                with self.subTest(f"{label}: {url}"):
                    response = self.client.post(url, body, format="json")
                    self.assertEqual(response.status_code, expected_status)
                    self.assertEqual(response.json()["code"], code)
        # Nothing reached the live process.
        self.live.offer.assert_not_called()
        self.live.answer.assert_not_called()

    def test_someone_elses_or_a_missing_session_is_404(self):
        other = make_speaker("lars@example.com", make_trainer("bo@example.com"))
        self.client.force_authenticate(other)
        for label, url in [("someone else's", self.join_url),
                           ("missing", reverse("api:session-join", args=[uuid.uuid4()]))]:
            with self.subTest(label):
                response = self.client.post(url)
                self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
                self.assertEqual(response.json()["code"], "session_not_yours")
        self.live.offer.assert_not_called()

    def test_live_process_errors(self):
        cases = [
            ("replaced by a newer offer: passed on", LiveError("connection_replaced", "Replaced.", 409), 409,
             "connection_replaced"),
            ("nothing waiting: passed on", LiveError("connection_not_found", "Nothing.", 404), 404,
             "connection_not_found"),
            ("unreachable: 503", LiveError(LIVE_UNAVAILABLE, "Can't be reached."), 503, LIVE_UNAVAILABLE),
            ("anything else: 503", LiveError("boom", "Broke.", 500), 503, "boom"),
        ]
        for label, error, expected_status, code in cases:
            self.live.offer.side_effect = error
            self.live.answer.side_effect = error
            for url, body in ((self.join_url, None), (self.answer_url, {"sdp": "v=0\r\n"})):
                with self.subTest(f"{label}: {url}"):
                    response = self.client.post(url, body, format="json")
                    self.assertEqual(response.status_code, expected_status)
                    self.assertEqual(response.json()["code"], code)

    def test_answer(self):
        response = self.client.post(self.answer_url, {"sdp": "v=0\r\nanswer\r\n"}, format="json")

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT, response.content)
        # The SDP exactly as sent, line break included.
        self.live.answer.assert_called_once_with(
            self.session.pk, self.speaker.pk, Connection.Kind.SPEAKER_FEEDBACK, "v=0\r\nanswer\r\n")

        with self.subTest("no sdp: 400 on the field, nothing passed on"):
            self.live.answer.reset_mock()
            response = self.client.post(self.answer_url, {}, format="json")
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn("sdp", response.json())
            self.live.answer.assert_not_called()
