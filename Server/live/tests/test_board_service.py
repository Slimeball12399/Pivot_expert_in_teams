import asyncio
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase
from django.utils import timezone

from live.Services import BoardService as board_service_module
from live.board_comms import protocol
from live.board_comms.commands import Command, Mode, OpState, Reason
from live.board_comms.protocol import FrameType
from live.Services.BoardService import (BOARD_IN_SESSION, BOARD_NOT_CONNECTED, COMMAND_TIMEOUT,
                                       BoardService)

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


def frame_type_of(frame):
    """The type byte of a frame as encode_frame makes it (length, type, payload)."""
    return frame[protocol.FRAME_LENGTH.size]


def payload_of(frame):
    return frame[protocol.FRAME_LENGTH.size + 1:]


class FakeBoard:
    """A connected board: records the frames sent to it and, when `answer`
    is set, answers each CMD with that CMD_RESULT (ok, reason), as the board
    would after a moment."""

    def __init__(self, service, board_id=101, session_id=None, streaming=False, answer=(True, 0)):
        self.service = service
        self.board_id = board_id
        self.session_id = session_id
        self.streaming = streaming
        self.answer = answer
        self.sent = []

    def send(self, frame):
        self.sent.append(frame)
        if self.answer is not None and frame_type_of(frame) == FrameType.CMD:
            cmd_id, _ = protocol.CMD.unpack(payload_of(frame))
            future = self.service.pending[(self.board_id, cmd_id)]
            asyncio.get_running_loop().call_soon(future.set_result, self.answer)


class CommandTests(SimpleTestCase):
    """send_command: the board gets a CMD and the answer comes back; never
    during a session, and never to a board that isn't there."""

    def setUp(self):
        self.boards = BoardService(tcp_port=0, udp_port=0, allow_insecure=True)

    def connect(self, **kwargs):
        board = FakeBoard(self.boards, **kwargs)
        self.boards.boards[101] = board
        return board

    async def code_of(self, command=Command.CALIBRATE):
        with self.assertRaises(ValidationError) as raised:
            await self.boards.send_command(101, command)
        return raised.exception.code

    async def test_the_board_accepts(self):
        board = self.connect()
        result = await self.boards.send_command(101, Command.CALIBRATE)
        self.assertEqual(result, {"command": "calibrate", "accepted": True})
        self.assertEqual(len(board.sent), 1)
        self.assertEqual(self.boards.pending, {}, "nothing is left waiting")
        result = await self.boards.send_command(101, Command.CLEAR_FAULT)
        self.assertEqual(result["command"], "clear_fault")
        self.assertEqual(len(board.sent), 2)

    async def test_each_command_has_its_own_id(self):
        board = self.connect()
        await self.boards.send_command(101, Command.CALIBRATE)
        await self.boards.send_command(101, Command.CALIBRATE)
        ids = [protocol.CMD.unpack(payload_of(frame))[0] for frame in board.sent]
        self.assertEqual(ids[1], (ids[0] + 1) & 0xFFFFFFFF)

    async def test_the_board_refuses(self):
        self.connect(answer=(False, Reason.BUSY))
        self.assertEqual(await self.code_of(), "busy")
        self.connect(answer=(False, Reason.INVALID_STATE))
        self.assertEqual(await self.code_of(Command.CLEAR_FAULT), "invalid_state")

    async def test_not_connected(self):
        self.assertEqual(await self.code_of(), BOARD_NOT_CONNECTED)

    async def test_refused_in_a_session_and_nothing_is_sent(self):
        with self.subTest("it streams"):
            board = self.connect(streaming=True)
            self.assertEqual(await self.code_of(), BOARD_IN_SESSION)
            self.assertEqual(board.sent, [])
        with self.subTest("its session has just ended and waits for the last batch"):
            session_id = uuid.uuid4()
            board = self.connect(session_id=session_id)
            self.boards.ending.add(session_id)
            self.assertEqual(await self.code_of(), BOARD_IN_SESSION)
            self.assertEqual(board.sent, [])

    async def test_no_answer(self):
        self.connect(answer=None)
        with mock.patch.object(board_service_module, "COMMAND_TIMEOUT_SECONDS", SHORT):
            self.assertEqual(await self.code_of(), COMMAND_TIMEOUT)
        self.assertEqual(self.boards.pending, {})

    async def test_the_board_disconnects_while_waiting(self):
        self.connect(answer=None)
        waiting = asyncio.ensure_future(self.boards.send_command(101, Command.CALIBRATE))
        await asyncio.sleep(0)
        for future in self.boards.pending.values():
            future.set_exception(ConnectionError())
        with self.assertRaises(ValidationError) as raised:
            await waiting
        self.assertEqual(raised.exception.code, BOARD_NOT_CONNECTED)


class SettingsTests(SimpleTestCase):
    """set_settings: the board's mode and difficulty go to it as a new STATE
    that leaves streaming as it is."""

    def setUp(self):
        self.boards = BoardService(tcp_port=0, udp_port=0, allow_insecure=True)

    def state_of(self, board):
        frame = board.sent[-1]
        self.assertEqual(frame_type_of(frame), FrameType.STATE)
        return protocol.STATE.unpack(payload_of(frame))

    def connect(self, streaming):
        board = FakeBoard(self.boards, streaming=streaming)
        board.live_key = b"\x00" * 32
        self.boards.boards[101] = board
        return board

    def test_sent_to_the_board(self):
        board = self.connect(streaming=True)
        self.assertIs(self.boards.set_settings(101, Mode.ACTIVE, 3), True)
        stream_on, _, _, mode, difficulty, _ = self.state_of(board)
        self.assertEqual((stream_on, mode, difficulty), (1, Mode.ACTIVE, 3), "still streaming")

    def test_passive_keeps_its_difficulty(self):
        board = self.connect(streaming=False)
        self.boards.set_settings(101, Mode.PASSIVE, 4)
        self.assertEqual(self.state_of(board)[0], 0, "not streaming, stays so")
        self.assertEqual(self.state_of(board)[3:5], (Mode.PASSIVE, 4))

    def test_a_board_that_is_away_gets_them_when_it_connects(self):
        self.assertIs(self.boards.set_settings(101, Mode.ACTIVE, 2), False)
        self.assertEqual(self.boards.board_settings(101), (Mode.ACTIVE, 2), "kept for its STATE")

    def test_a_board_nobody_has_set_is_passive_and_1(self):
        self.assertEqual(self.boards.board_settings(101), (Mode.PASSIVE, 1))

    def test_the_board_says_what_it_is_in(self):
        sample = lambda op_state, difficulty: SimpleNamespace(op_state=op_state, difficulty=difficulty)  # noqa: E731
        self.boards.learn_state(101, sample(OpState.ACTIVE, 4))
        self.assertEqual(self.boards.board_settings(101), (Mode.ACTIVE, 4))
        with self.subTest("no difficulty in the sample: it keeps the one it had"):
            self.boards.learn_state(101, sample(OpState.PASSIVE, 0))
            self.assertEqual(self.boards.board_settings(101), (Mode.PASSIVE, 4))
        with self.subTest("a sample that is neither passive nor active says nothing"):
            self.boards.learn_state(101, sample(OpState.CALIBRATING, 2))
            self.assertEqual(self.boards.board_settings(101), (Mode.PASSIVE, 4))
