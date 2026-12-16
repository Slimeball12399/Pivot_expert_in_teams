import json
import tempfile
import uuid
from datetime import timedelta
from pathlib import Path
from unittest import mock

from asgiref.sync import async_to_sync
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from accounts.tests.utils import make_speaker, make_trainer
from core.models import Board, Session, Talk
from core.services.TalksService import SESSION_NOT_LIVE, TALK_ALREADY_OPEN
from live.board_comms.commands import Mode
from live.models import Connection, Recording
from live.Services.AudioService import AudioService
from live.Services.CommandsService import (
    BOARD_OFFLINE,
    INVALID_COMMAND,
    INVALID_VALUE,
    NO_BOARD,
    NO_OPEN_TALK,
    NOT_ALLOWED,
    Command,
    CommandsService,
)

# CommandsService: the control channel's commands and replies, and the
# recording following them. No WebRTC: a fake channel records what is sent,
# the recordings go to a temporary folder. A dropped connection pausing the talk is
# tested with the connections.
# The talk rules themselves are tested with the talks service.


class FakeChannel:
    """Stands in for the aiortc data channel: keeps what is sent."""

    def __init__(self, ready_state="open"):
        self.readyState = ready_state
        self.sent = []

    def send(self, message):
        self.sent.append(json.loads(message))


class CommandsServiceTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.trainer = make_trainer("anne@example.com")
        cls.speaker = make_speaker("mikkel@example.com", trainer=cls.trainer)

    def setUp(self):
        self.session = Session.objects.create(
            trainer=self.trainer, speaker=self.speaker.speaker_profile, status=Session.Status.LIVE,
            started_at=timezone.now() - timedelta(minutes=5))
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.audio = AudioService(Path(folder.name))
        self.addCleanup(self.audio.close)
        self.service = CommandsService(self.audio)
        self.connection = self.make_connection(self.trainer.user, Connection.Kind.TRAINER_AUDIO)

    def make_connection(self, user, kind, channel=None):
        return Connection(session_id=self.session.id, user_id=user.id, kind=kind, peer=None,
                          channel=channel or FakeChannel(), now=timezone.now())

    def command(self, type: Command, command_id=1, connection=None):
        """Sends one command, as the browser does, and returns the reply."""
        connection = connection or self.connection
        async_to_sync(self.service.handle)(connection, json.dumps({"id": command_id, "type": type}))
        return connection.channel.sent[-1]


class SettingTests(CommandsServiceTestCase):
    """set_mode, set_difficulty and get_board: the live screen's two dropdowns.
    Nothing is saved: the board's mode and difficulty are the live process's
    knowledge (from the board and from what was sent to it); they are sent to
    the board when they change, only between talks, and a talk keeps what the
    board was in when it started."""

    def setUp(self):
        super().setUp()
        self.board = Board.objects.create(id=101, token="a" * 64, name="PV-0101", studio="Studio A")
        Session.objects.filter(pk=self.session.pk).update(board=self.board)

    def setting(self, type, value=None, command_id=1, connection=None):
        connection = connection or self.connection
        message = {"id": command_id, "type": type}
        if value is not None:
            message["value"] = value
        async_to_sync(self.service.handle)(connection, json.dumps(message))
        return connection.channel.sent[-1]

    def start(self, command_id=10):
        async_to_sync(self.service.handle)(
            self.connection, json.dumps({"id": command_id, "type": Command.START_TALK}))
        return self.connection.channel.sent[-1]

    def open_talk(self):
        return Talk.objects.get(session=self.session, status=Talk.Status.RECORDING)

    def test_the_board_is_asked_and_told(self):
        with self.subTest("a board nobody has set: passive, 1"):
            self.assertEqual(self.setting(Command.GET_BOARD), {
                "id": 1, "type": "ok", "board": {"mode": "passive", "difficulty": 1}})
        with self.subTest("the mode"):
            self.assertEqual(self.setting(Command.SET_MODE, "active", command_id=2), {
                "id": 2, "type": "ok", "board": {"mode": "active", "difficulty": 1}})
        with self.subTest("the difficulty, in either mode"):
            self.assertEqual(self.setting(Command.SET_DIFFICULTY, 4, command_id=3), {
                "id": 3, "type": "ok", "board": {"mode": "active", "difficulty": 4}})
        with self.subTest("asked again: the same"):
            self.assertEqual(self.setting(Command.GET_BOARD, command_id=4)["board"], {"mode": "active", "difficulty": 4})

    def test_a_talk_keeps_what_the_board_was_in_when_it_started(self):
        self.setting(Command.SET_MODE, "active")
        self.setting(Command.SET_DIFFICULTY, 4, command_id=2)
        self.assertEqual(self.start()["type"], "ok")
        talk = self.open_talk()
        self.assertEqual((talk.board_mode, talk.difficulty), ("active", 4))
        with self.subTest("not changeable during the talk, but it can be asked"):
            self.assertEqual(self.setting(Command.SET_DIFFICULTY, 2, command_id=3)["code"], TALK_ALREADY_OPEN)
            self.assertEqual(self.setting(Command.SET_MODE, "passive", command_id=4)["code"], TALK_ALREADY_OPEN)
            self.assertEqual(self.setting(Command.GET_BOARD, command_id=5)["board"], {"mode": "active", "difficulty": 4})
        with self.subTest("the next talk gets the new setting, the earlier keeps its own"):
            Talk.objects.filter(pk=talk.pk).update(status=Talk.Status.COMPLETED)
            self.setting(Command.SET_DIFFICULTY, 2, command_id=6)
            self.start(command_id=11)
            self.assertEqual(self.open_talk().difficulty, 2)
            talk.refresh_from_db()
            self.assertEqual(talk.difficulty, 4)

    def test_the_board_is_told_the_moment_it_changes(self):
        self.service.boards = mock.Mock()
        self.service.boards.board_settings.return_value = (Mode.PASSIVE, 1)
        self.setting(Command.SET_MODE, "active")
        self.service.boards.set_settings.assert_called_with(self.board.id, Mode.ACTIVE, 1)
        self.service.boards.board_settings.return_value = (Mode.ACTIVE, 1)
        self.setting(Command.SET_DIFFICULTY, 3, command_id=2)
        self.service.boards.set_settings.assert_called_with(self.board.id, Mode.ACTIVE, 3)

    def test_a_value_that_is_not_a_choice(self):
        cases = [(Command.SET_MODE, "hard"), (Command.SET_MODE, None), (Command.SET_MODE, 1),
                 (Command.SET_DIFFICULTY, 0), (Command.SET_DIFFICULTY, 6), (Command.SET_DIFFICULTY, "3"),
                 (Command.SET_DIFFICULTY, 2.5), (Command.SET_DIFFICULTY, True), (Command.SET_DIFFICULTY, None)]
        for type, value in cases:
            with self.subTest(type=type, value=value):
                self.assertEqual(self.setting(type, value)["code"], INVALID_VALUE)
        self.assertEqual(self.setting(Command.GET_BOARD)["board"], {"mode": "passive", "difficulty": 1})

    def test_only_while_the_session_is_live_and_has_a_board(self):
        with self.subTest("no board"):
            Session.objects.filter(pk=self.session.pk).update(board=None)
            self.assertEqual(self.setting(Command.SET_MODE, "active")["code"], NO_BOARD)
        with self.subTest("not live"):
            Session.objects.filter(pk=self.session.pk).update(status=Session.Status.FINISHED)
            self.assertEqual(self.setting(Command.SET_MODE, "active")["code"], SESSION_NOT_LIVE)

    def test_only_the_trainers_connection(self):
        phone = self.make_connection(self.speaker, Connection.Kind.SPEAKER_FEEDBACK)
        self.assertEqual(self.setting(Command.SET_MODE, "active", connection=phone)["code"], NOT_ALLOWED)


class CommandTests(CommandsServiceTestCase):
    def test_start_pause_resume(self):
        # What the browser sends; finish and discard are HTTP.
        self.assertEqual(list(Command), ["start_talk", "pause_talk", "resume_talk", "set_mode", "set_difficulty", "get_board"])

        with self.subTest("start: a recording talk, number 1, the reply with the browser's id"):
            reply = self.command(Command.START_TALK, command_id=7)
            talk = Talk.objects.get(session=self.session)
            self.assertEqual(reply, {"id": 7, "type": "ok", "talk": {
                "id": str(talk.id), "number": 1, "status": "RECORDING"}})
        with self.subTest("pause: the open talk, no talk id needed"):
            self.assertEqual(self.command(Command.PAUSE_TALK)["talk"]["status"], "PAUSED")
            self.assertEqual(talk.pauses.filter(resumed_at=None).count(), 1)
        with self.subTest("resume"):
            self.assertEqual(self.command(Command.RESUME_TALK)["talk"]["status"], "RECORDING")
            self.assertEqual(talk.pauses.filter(resumed_at=None).count(), 0)
        with self.subTest("a second start while one is open: TalksService's error"):
            reply = self.command(Command.START_TALK, command_id=8)
            self.assertEqual((reply["id"], reply["type"], reply["code"]), (8, "error", TALK_ALREADY_OPEN))

    def test_the_recording_follows_the_commands(self):
        talk_id = uuid.UUID(self.command(Command.START_TALK)["talk"]["id"])
        recording = self.audio.recordings[self.session.id]

        with self.subTest("start: the talk's recording, writing"):
            self.assertEqual(recording.talk_id, talk_id)
            self.assertEqual(recording.state, Recording.State.RECORDING)
        with self.subTest("pause"):
            self.command(Command.PAUSE_TALK)
            self.assertEqual(recording.state, Recording.State.PAUSED)
        with self.subTest("resume"):
            self.command(Command.RESUME_TALK)
            self.assertEqual(recording.state, Recording.State.RECORDING)
        with self.subTest("a refused command leaves it as it was"):
            self.command(Command.START_TALK)  # talk_already_open
            self.assertIs(self.audio.recordings[self.session.id], recording)
            self.assertFalse(recording.file.closed)

        # Last, because it forgets the recording.
        with self.subTest("resume after a live restart: the talk's file carries on"):
            self.command(Command.PAUSE_TALK)
            self.audio.close()  # the restart: no recordings in memory any more
            self.command(Command.RESUME_TALK)
            again = self.audio.recordings[self.session.id]
            self.assertEqual((again.talk_id, again.path), (talk_id, recording.path))
            self.assertEqual(again.state, Recording.State.RECORDING)

    def test_the_next_talk_gets_the_next_number(self):
        Talk.objects.create(session=self.session, status=Talk.Status.COMPLETED,
                            started_at=timezone.now() - timedelta(minutes=3))
        Talk.objects.create(session=self.session, status=Talk.Status.DISCARDED,
                            started_at=timezone.now() - timedelta(minutes=2))  # counts: numbers stay put
        self.assertEqual(self.command(Command.START_TALK)["talk"]["number"], 3)

    def test_rejects(self):
        with self.subTest("pause or resume without an open talk"):
            for command in (Command.PAUSE_TALK, Command.RESUME_TALK):
                self.assertEqual(self.command(command)["code"], NO_OPEN_TALK)

        cases = [
            ("not JSON", "pause please", None),
            ("no id", json.dumps({"type": "pause_talk"}), None),
            ("an id that isn't a number", json.dumps({"id": "7", "type": "pause_talk"}), None),
            ("finish goes over HTTP", json.dumps({"id": 3, "type": "finish_talk"}), 3),
            ("an unknown command", json.dumps({"id": 4, "type": "dance"}), 4),
        ]
        for label, message, command_id in cases:
            with self.subTest(label):
                async_to_sync(self.service.handle)(self.connection, message)
                reply = self.connection.channel.sent[-1]
                self.assertEqual((reply["id"], reply["code"]), (command_id, INVALID_COMMAND))

        with self.subTest("run_command (used by ConnectionService too) refuses anything else"):
            # With a talk going on, so it gets past the open talk check.
            Talk.objects.create(session=self.session, status=Talk.Status.RECORDING,
                                started_at=timezone.now())
            with self.assertRaises(ValidationError) as caught:
                async_to_sync(self.service.run_command)(self.connection, "finish_talk")
            self.assertEqual(caught.exception.code, INVALID_COMMAND)
            Talk.objects.all().delete()

        with self.subTest("the speaker's connection can't control talks"):
            phone = self.make_connection(self.speaker, Connection.Kind.SPEAKER_FEEDBACK)
            self.assertEqual(self.command(Command.START_TALK, connection=phone)["code"], NOT_ALLOWED)

        with self.subTest("a session that isn't live: TalksService's error"):
            Session.objects.filter(pk=self.session.pk).update(status=Session.Status.FINISHED)
            self.assertEqual(self.command(Command.START_TALK)["code"], "session_not_live")
        self.assertFalse(Talk.objects.exists())

    def test_a_closed_channel_gets_no_reply(self):
        closed = self.make_connection(self.trainer.user, Connection.Kind.TRAINER_AUDIO,
                                      FakeChannel(ready_state="closed"))
        async_to_sync(self.service.handle)(closed, json.dumps({"id": 1, "type": "start_talk"}))
        self.assertEqual(closed.channel.sent, [])
        # The command still ran.
        self.assertTrue(Talk.objects.filter(session=self.session, status=Talk.Status.RECORDING).exists())


class FakeBoards:
    """Stands in for the board gateway: whether the session's board is
    connected (board_connected), and what the commands told it."""

    def __init__(self, connected=True):
        self.connected = connected
        self.calls = []

    def board_connected(self, session_id):
        return self.connected

    def start_recording(self, session_id, talk_id, at):
        self.calls.append("start")

    def pause_recording(self, session_id, at):
        self.calls.append("pause")


class BoardOfflineTests(CommandsServiceTestCase):
    """While the session's board is away, no talk starts or resumes: it would
    be recorded without stability data. Pausing still works."""

    def setUp(self):
        super().setUp()
        self.boards = FakeBoards()
        self.service = CommandsService(self.audio, self.boards)

    def test_start_and_resume_are_refused(self):
        self.command(Command.START_TALK)
        self.command(Command.PAUSE_TALK)
        self.boards.connected = False
        for command in [Command.RESUME_TALK, Command.START_TALK]:
            with self.subTest(command):
                reply = self.command(command)
                self.assertEqual((reply["type"], reply["code"]), ("error", BOARD_OFFLINE))
        talk = Talk.objects.get(session=self.session)
        self.assertEqual(talk.status, Talk.Status.PAUSED)
        self.assertEqual(self.boards.calls, ["start", "pause"])

        with self.subTest("back: resume works again"):
            self.boards.connected = True
            self.assertEqual(self.command(Command.RESUME_TALK)["type"], "ok")

    def test_pause_works_while_it_is_away(self):
        self.command(Command.START_TALK)
        self.boards.connected = False
        self.assertEqual(self.command(Command.PAUSE_TALK)["type"], "ok")

    def test_a_session_without_a_board_is_not_held_up(self):
        self.boards.connected = None
        self.assertEqual(self.command(Command.START_TALK)["type"], "ok")


class TalkEventsTests(CommandsServiceTestCase):
    """on_talk_changed: what the speaker's phone is told after each command
    that worked (runtime sends it as the "talk" message)."""

    def setUp(self):
        super().setUp()
        self.events = []
        self.service.on_talk_changed = lambda session_id, event, talk: self.events.append((session_id, event, talk))

    def test_each_command_that_worked(self):
        self.command(Command.START_TALK)
        self.command(Command.PAUSE_TALK)
        self.command(Command.RESUME_TALK)
        talk = Talk.objects.get(session=self.session)

        self.assertEqual([event for _, event, _ in self.events], ["started", "paused", "resumed"])
        self.assertEqual({session_id for session_id, _, _ in self.events}, {self.session.id})
        self.assertEqual(self.events[0][2], {"id": str(talk.id), "number": 1, "status": "RECORDING"})
        self.assertEqual(self.events[1][2]["status"], "PAUSED")
        self.assertEqual(self.events[2][2]["status"], "RECORDING")

    def test_a_refused_command_tells_nobody(self):
        with self.subTest("no talk to pause"):
            self.command(Command.PAUSE_TALK)
        with self.subTest("a second start"):
            self.command(Command.START_TALK)
            self.command(Command.START_TALK)
        self.assertEqual([event for _, event, _ in self.events], ["started"])
