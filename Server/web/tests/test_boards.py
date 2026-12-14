from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.tests.utils import make_speaker, make_trainer
from core.models import Board, Session

URL = reverse("web:boards")

# GET /boards/: the boards as JSON for the web pages (the session dialog asks
# for ?status=online). The filter and search themselves are list_boards',
# tested in core/tests/test_boards_service.py.


class BoardListTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.trainer = make_trainer("anne@example.com")
        cls.speaker = make_speaker("mikkel@example.com", trainer=cls.trainer)
        Board.objects.create(id=101, token="a" * 64, name="PV-0101", studio="Studio A", status=Board.Status.ONLINE)
        Board.objects.create(id=102, token="b" * 64, name="PV-0102", studio="Studio B")

    def setUp(self):
        self.client.force_login(self.trainer.user)

    def test_lists_boards(self):
        self.assertEqual(URL, "/boards/")
        with self.subTest("every board, as the API shows it, never the token"):
            boards = self.client.get(URL).json()["boards"]
            self.assertEqual([board["id"] for board in boards], [101, 102])
            self.assertEqual(boards[0]["name"], "PV-0101")
            self.assertEqual(boards[0]["studio"], "Studio A")
            self.assertEqual(boards[0]["status"], "online")
            self.assertNotIn("token", boards[0])
        with self.subTest("?status=online: the free ones, for the session dialog"):
            boards = self.client.get(URL, {"status": "online"}).json()["boards"]
            self.assertEqual([board["id"] for board in boards], [101])
        with self.subTest("?q=: by name or studio"):
            boards = self.client.get(URL, {"q": "studio b"}).json()["boards"]
            self.assertEqual([board["id"] for board in boards], [102])

    def test_a_board_in_session_has_its_live_session(self):
        board = Board.objects.get(id=102)
        board.status = Board.Status.IN_SESSION
        board.save()
        session = Session.objects.create(trainer=self.trainer, speaker=self.speaker.speaker_profile,
                                         status=Session.Status.LIVE, board=board,
                                         started_at=timezone.now() - timedelta(minutes=5))
        boards = {board["id"]: board for board in self.client.get(URL).json()["boards"]}
        self.assertIsNone(boards[101]["live_session"])
        self.assertEqual(boards[102]["live_session"], {
            "trainer": "Anne Trainer",
            "started_at": session.started_at.isoformat().replace("+00:00", "Z")})

    def test_rejects(self):
        with self.subTest("an unknown status: 400"):
            response = self.client.get(URL, {"status": "busy"})
            self.assertEqual(response.status_code, 400)
            self.assertIn("status", response.json()["errors"])
        with self.subTest("only GET"):
            self.assertEqual(self.client.post(URL).status_code, 405)
        with self.subTest("a speaker: not allowed"):
            self.client.force_login(self.speaker)
            self.assertEqual(self.client.get(URL).status_code, 403)
        with self.subTest("logged out: to the login page"):
            self.client.logout()
            self.assertEqual(self.client.get(URL).status_code, 302)
