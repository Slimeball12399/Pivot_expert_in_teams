from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.tests.utils import make_speaker, make_trainer
from core.models import Board

# The board endpoints' HTTP layer. The rules are list_boards' and
# reset_token's, tested in core/tests/test_boards_service.py.


class BoardListEndpointTests(APITestCase):
    def setUp(self):
        self.trainer = make_trainer("anne@example.com")
        Board.objects.create(id=101, token="a" * 64, name="PV-0101", studio="Studio A", status=Board.Status.ONLINE)
        Board.objects.create(id=102, token="b" * 64, name="PV-0102", studio="Office")
        self.client.force_authenticate(self.trainer.user)

    def test_filters_and_search(self):
        url = reverse("api:boards")
        with self.subTest("every board, with its name and status, never the token"):
            boards = self.client.get(url).json()
            self.assertEqual([board["id"] for board in boards], [101, 102])
            self.assertEqual((boards[0]["name"], boards[0]["status"]), ("PV-0101", "online"))
            self.assertNotIn("token", boards[0])
        with self.subTest("?status="):
            self.assertEqual([board["id"] for board in self.client.get(url, {"status": "offline"}).json()], [102])
        with self.subTest("?q="):
            self.assertEqual([board["id"] for board in self.client.get(url, {"q": "office"}).json()], [102])
        with self.subTest("an unknown status: 400"):
            self.assertEqual(self.client.get(url, {"status": "busy"}).status_code, status.HTTP_400_BAD_REQUEST)


class BoardTokenEndpointTests(APITestCase):
    def setUp(self):
        self.trainer = make_trainer("anne@example.com")
        self.speaker = make_speaker("mikkel@example.com", self.trainer)
        self.board = Board.objects.create(id=101, token="a" * 64, name="PV-0101", studio="Studio A")  # offline
        self.url = reverse("api:board_token", args=[self.board.id])
        self.client.force_authenticate(self.trainer.user)

    def test_a_new_token(self):
        self.assertEqual(self.url, f"/api/boards/{self.board.id}/token/")
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        body = response.json()
        self.assertEqual((body["id"], body["name"]), (self.board.id, "PV-0101"))
        self.assertEqual(len(body["token"]), 64)
        self.assertNotEqual(body["token"], "a" * 64)
        self.board.refresh_from_db()
        self.assertEqual(self.board.token, body["token"])

    def test_rejects(self):
        with self.subTest("an online board: 409"):
            Board.objects.filter(id=self.board.id).update(status=Board.Status.ONLINE)
            response = self.client.post(self.url)
            self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
            self.assertEqual(response.json()["code"], "board_not_offline")
        with self.subTest("a board that isn't there: 404"):
            response = self.client.post(reverse("api:board_token", args=[999]))
            self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        with self.subTest("a speaker: 403"):
            self.client.force_authenticate(self.speaker)
            self.assertEqual(self.client.post(self.url).status_code, status.HTTP_403_FORBIDDEN)
        self.board.refresh_from_db()
        self.assertEqual(self.board.token, "a" * 64)
