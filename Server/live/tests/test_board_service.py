import asyncio
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase
from django.utils import timezone

from live.Services import BoardService as board_service_module
from live.Services.BoardService import BoardService

# BoardService: whether a session's board is connected, and how long a closed
# stretch waits for a board that is away (keep_for_board). No sockets: the
# gateway is never started, connected boards are stand-ins, and the waits are
# made short (CLOSING_SECONDS, OFFLINE_KEEP_SECONDS).

SHORT = 0.02


@mock.patch.object(board_service_module, "CLOSING_SECONDS", SHORT)
class KeepForBoardTests(SimpleTestCase):
    def setUp(self):
        self.boards = BoardService(tcp_port=0, udp_port=0, allow_insecure=True)
        self.session_id = uuid.uuid4()
        self.boards.session_boards[self.session_id] = 101
        self.forgotten = []

    def connect(self, seconds_ago=60):
        self.boards.boards[101] = SimpleNamespace(connected_at=timezone.now() - timedelta(seconds=seconds_ago))

    def test_board_connected(self):
        self.assertIs(self.boards.board_connected(self.session_id), False)
        self.connect()
        self.assertIs(self.boards.board_connected(self.session_id), True)
        self.assertIsNone(self.boards.board_connected(uuid.uuid4()))

    async def wait(self, checks=3):
        await asyncio.sleep(SHORT * checks + SHORT / 2)

    async def test_connected_forgotten_after_closing(self):
        self.connect()
        self.boards.keep_for_board(self.session_id, timezone.now(), lambda: self.forgotten.append(1))
        await self.wait(1)
        self.assertEqual(self.forgotten, [1])

    async def test_kept_while_the_board_is_away_then_forgotten_once_back(self):
        self.boards.keep_for_board(self.session_id, timezone.now(), lambda: self.forgotten.append(1))
        await self.wait()
        self.assertEqual(self.forgotten, [], "kept while away")
        # Back long enough ago that its samples sent again have arrived.
        self.connect(seconds_ago=60)
        await self.wait(2)
        self.assertEqual(self.forgotten, [1])

    async def test_given_up_after_offline_keep(self):
        with mock.patch.object(board_service_module, "OFFLINE_KEEP_SECONDS", 0):
            self.boards.keep_for_board(self.session_id, timezone.now(), lambda: self.forgotten.append(1))
            await self.wait(1)
        self.assertEqual(self.forgotten, [1], "the board can't have kept them any longer")
