from django.core.exceptions import ValidationError
from django.test import TestCase

from accounts.tests.utils import make_speaker, make_trainer
from core.models import Board
from core.services.BoardsService import (
    BOARD_NOT_OFFLINE,
    INVALID_STATUS,
    NOT_ADMIN,
    create_board,
    list_boards,
    reset_token,
    update_board,
)

# list_boards: the one filter behind every board list (the API's and the
# web's GET boards/?status=&q=). The endpoints get their own tests.


class ListBoardsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.trainer = make_trainer("anne@example.com")
        cls.speaker = make_speaker("mikkel@example.com", cls.trainer)
        cls.studio_a = Board.objects.create(id=30142, token="a" * 64, name="PV-0142", studio="Studio A", status=Board.Status.ONLINE)
        cls.studio_b = Board.objects.create(id=139, token="b" * 64, name="PV-0139", studio="Studio B",
                                            status=Board.Status.IN_SESSION)
        cls.office = Board.objects.create(id=101, token="c" * 64, name="Travel kit", studio="Office")  # offline by default

    def ids(self, **kwargs):
        return [board.id for board in list_boards(user=self.trainer.user, **kwargs)]

    def test_every_board_by_number(self):
        self.assertEqual(self.ids(), [101, 139, 30142])

    def test_by_status(self):
        cases = [
            ("online", ["online"], [30142]),
            ("in a session", ["in_session"], [139]),
            ("offline: the default before a board connects", ["offline"], [101]),
            ("several", ["online", "in_session"], [139, 30142]),
        ]
        for label, statuses, expected in cases:
            with self.subTest(label):
                self.assertEqual(self.ids(statuses=statuses), expected)

    def test_search(self):
        cases = [
            ("part of the name, any case", "pv-01", [139, 30142]),
            ("a name", "travel", [101]),
            ("part of the studio, any case", "studio", [139, 30142]),
            ("one studio", "office", [101]),
            ("part of the number", "3014", [30142]),
            ("the whole number", "30142", [30142]),
            ("spaces around it", "  office  ", [101]),
            ("blank: no search", "  ", [101, 139, 30142]),
            ("nothing matches", "garage", []),
        ]
        for label, query, expected in cases:
            with self.subTest(label):
                self.assertEqual(self.ids(query=query), expected)

    def test_status_and_search_together(self):
        self.assertEqual(self.ids(statuses=["online"], query="studio"), [30142])

    def test_names_are_unique(self):
        with self.subTest("adding a board with a name another has"):
            with self.assertRaises(ValidationError) as ctx:
                create_board(user=self.trainer.user, name="PV-0142", studio="Studio C")
            self.assertIn("name", ctx.exception.error_dict)
        with self.subTest("renaming one to it"):
            with self.assertRaises(ValidationError) as ctx:
                update_board(user=self.trainer.user, board_id=self.office.id, name="PV-0139")
            self.assertIn("name", ctx.exception.error_dict)
        with self.subTest("a new name is fine, and starts offline"):
            board = create_board(user=self.trainer.user, name="PV-0200", studio="Studio C")
            self.assertEqual(board.status, Board.Status.OFFLINE)
            self.assertEqual(update_board(user=self.trainer.user, board_id=board.id, name="PV-0201").name, "PV-0201")

    def test_reset_token(self):
        # The office board is offline.
        board = reset_token(user=self.trainer.user, board_id=self.office.id)
        self.office.refresh_from_db()
        with self.subTest("a new 64-character token, stored (encrypted)"):
            self.assertEqual(len(board.token), 64)
            self.assertNotEqual(board.token, "c" * 64)
            self.assertEqual(self.office.token, board.token)
        with self.subTest("the number and name stay"):
            self.assertEqual((self.office.id, self.office.name), (101, "Travel kit"))

    def test_reset_token_rejects(self):
        for label, board, token in [("an online board", self.studio_a, "a" * 64),
                                    ("a board in a session", self.studio_b, "b" * 64)]:
            with self.subTest(label):
                with self.assertRaises(ValidationError) as ctx:
                    reset_token(user=self.trainer.user, board_id=board.id)
                self.assertEqual(ctx.exception.code, BOARD_NOT_OFFLINE)
                board.refresh_from_db()
                self.assertEqual(board.token, token)
        with self.subTest("a speaker"):
            with self.assertRaises(ValidationError) as ctx:
                reset_token(user=self.speaker, board_id=self.office.id)
            self.assertEqual(ctx.exception.code, NOT_ADMIN)

    def test_rejects(self):
        with self.subTest("an unknown status"):
            with self.assertRaises(ValidationError) as ctx:
                list_boards(user=self.trainer.user, statuses=["busy"])
            self.assertEqual(ctx.exception.code, INVALID_STATUS)
        with self.subTest("a speaker"):
            with self.assertRaises(ValidationError) as ctx:
                list_boards(user=self.speaker)
            self.assertEqual(ctx.exception.code, NOT_ADMIN)
