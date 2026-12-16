from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.tests.utils import make_speaker, make_trainer
from core.models import Board, Session
from live.client import LiveError

URL = reverse("web:boards")

# GET /boards/: the boards as JSON for the web pages (the session dialog asks
# for ?status=online). The filter and search themselves are list_boards',
# tested with the boards service.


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


# GET /devices/: the boards as cards, 12 to a page, each with its whole setup
# and the two command buttons.

DEVICES = reverse("web:devices")


class DevicesPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.trainer = make_trainer("anne@example.com")
        cls.speaker = make_speaker("mikkel@example.com", trainer=cls.trainer)
        Board.objects.create(id=101, token="a" * 64, name="PV-0101", studio="Studio A", status=Board.Status.ONLINE,
                             wifi="Office", firmware_version=0x0201)
        Board.objects.create(id=102, token="b" * 64, name="PV-0102", studio="Studio B")

    def setUp(self):
        self.client.force_login(self.trainer.user)

    def test_shows_every_board_as_a_card(self):
        self.assertEqual(DEVICES, "/devices/")
        response = self.client.get(DEVICES)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([board.id for board in response.context["page"]], [101, 102])
        self.assertContains(response, "PV-0101")
        self.assertContains(response, "Studio B")
        self.assertContains(response, "Office")
        with self.subTest("the firmware as version.minor"):
            self.assertEqual(response.context["page"].object_list[0].firmware_label, "2.1")
            self.assertIsNone(response.context["page"].object_list[1].firmware_label)
        with self.subTest("two buttons on each card, to that board's URLs"):
            self.assertContains(response, reverse("web:board_calibrate", args=[101]))
            self.assertContains(response, reverse("web:board_clear_fault", args=[102]))
            self.assertContains(response, "data-board-command", count=4)

    def test_filters_and_searches(self):
        with self.subTest("?status=online"):
            response = self.client.get(DEVICES, {"status": "online"})
            self.assertEqual([board.id for board in response.context["page"]], [101])
        with self.subTest("?q="):
            response = self.client.get(DEVICES, {"q": "studio b"})
            self.assertEqual([board.id for board in response.context["page"]], [102])
        with self.subTest("an unknown status shows all"):
            response = self.client.get(DEVICES, {"status": "busy"})
            self.assertEqual(response.context["status"], "all")
            self.assertEqual(response.context["board_count"], 2)

    def test_pages_of_twelve(self):
        for number in range(103, 120):
            Board.objects.create(id=number, token=f"{number:064d}", name=f"PV-{number}", studio="Studio C")
        response = self.client.get(DEVICES)
        self.assertEqual(len(response.context["page"]), 12)
        self.assertEqual(response.context["page"].paginator.num_pages, 2)
        self.assertEqual(len(self.client.get(DEVICES, {"page": 2}).context["page"]), 7)

    def test_rejects(self):
        with self.subTest("a speaker: not allowed"):
            self.client.force_login(self.speaker)
            self.assertEqual(self.client.get(DEVICES).status_code, 403)
        with self.subTest("logged out: to the login page"):
            self.client.logout()
            self.assertEqual(self.client.get(DEVICES).status_code, 302)


class BoardCommandTests(TestCase):
    """POST /boards/<id>/calibrate/ and /clear-fault/. The live process is
    mocked (LiveClient); what it says is what the browser gets."""

    @classmethod
    def setUpTestData(cls):
        cls.trainer = make_trainer("anne@example.com")
        cls.speaker = make_speaker("mikkel@example.com", trainer=cls.trainer)
        cls.board = Board.objects.create(id=101, token="a" * 64, name="PV-0101", studio="Studio A",
                                         status=Board.Status.ONLINE)
        cls.calibrate = reverse("web:board_calibrate", args=[101])
        cls.clear_fault = reverse("web:board_clear_fault", args=[101])

    def setUp(self):
        self.client.force_login(self.trainer.user)
        patcher = mock.patch("web.views.boards.LiveClient")
        self.live = patcher.start().return_value
        self.addCleanup(patcher.stop)
        self.live.board_command.return_value = {"command": "calibrate", "accepted": True}

    def test_the_urls(self):
        self.assertEqual(self.calibrate, "/boards/101/calibrate/")
        self.assertEqual(self.clear_fault, "/boards/101/clear-fault/")

    def test_calibrate_and_clear_fault_go_to_the_live_process(self):
        with self.subTest("calibrate"):
            response = self.client.post(self.calibrate)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"ok": True, "command": "calibrate", "accepted": True})
            self.live.board_command.assert_called_with(101, "calibrate")
        with self.subTest("clear fault"):
            self.live.board_command.return_value = {"command": "clear_fault", "accepted": True}
            response = self.client.post(self.clear_fault)
            self.assertEqual(response.json()["command"], "clear_fault")
            self.live.board_command.assert_called_with(101, "clear_fault")

    def test_a_board_in_a_session_is_refused_without_asking_the_live_process(self):
        Board.objects.filter(id=101).update(status=Board.Status.IN_SESSION)
        response = self.client.post(self.calibrate)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "board_in_session")
        self.live.board_command.assert_not_called()

    def test_what_the_live_process_says_comes_back(self):
        cases = [
            ("not connected: a conflict, the board exists", LiveError("board_offline", "The board isn't connected.", 404), 409, "board_offline"),
            ("the board's refusal", LiveError("busy", "The board is busy.", 409), 409, "busy"),
            ("no answer from the board", LiveError("command_timeout", "No answer.", 504), 504, "command_timeout"),
            ("the live process is down", LiveError("live_unavailable", "Down."), 503, "live_unavailable"),
        ]
        for name, error, status, code in cases:
            with self.subTest(name):
                self.live.board_command.side_effect = error
                response = self.client.post(self.calibrate)
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json()["code"], code)
                self.assertTrue(response.json()["errors"]["__all__"])

    def test_rejects(self):
        with self.subTest("a board that doesn't exist: 404"):
            self.assertEqual(self.client.post("/boards/999/calibrate/").status_code, 404)
        with self.subTest("only POST"):
            self.assertEqual(self.client.get(self.calibrate).status_code, 405)
        with self.subTest("a speaker: not allowed"):
            self.client.force_login(self.speaker)
            self.assertEqual(self.client.post(self.calibrate).status_code, 403)
        with self.subTest("logged out: to the login page"):
            self.client.logout()
            self.assertEqual(self.client.post(self.calibrate).status_code, 302)
        self.live.board_command.assert_not_called()
