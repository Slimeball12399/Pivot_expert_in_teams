"""The commands a trainer's browser sends over a connection's "control" data
channel (live.models.Connection.channel), and the replies.

Over the channel: start_talk, pause_talk and resume_talk. Finishing and
discarding a talk go over HTTP (finishing can carry the exact WAV). The rules
stay in core.services.TalksService; this only reads the message, finds the
talk and replies.

Also set_mode and set_difficulty, the live screen's two dropdowns for the
session's board, sent to the board (BoardService) the moment they change, and
get_board, which asks what the board is in now (the dropdowns start from it).
Nothing is saved on the board or the session: the live process knows the board's
state from what the board streams and what was sent to it. The difficulty (1 to
5, in both modes: how much power the actuators get) and the mode can only change
between talks: a talk keeps what the board was in when it started (Talk.board_mode,
Talk.difficulty, copied by start_talk).

A command, JSON:     {"id": 7, "type": "pause_talk"}
The reply:           {"id": 7, "type": "ok", "talk": {"id": "...", "number": 2, "status": "PAUSED"}}
                     {"id": 7, "type": "error", "code": "invalid_transition", "detail": "..."}
A setting:           {"id": 8, "type": "set_mode", "value": "active"}      (passive or active)
                     {"id": 9, "type": "set_difficulty", "value": 3}       (1 to 5, no talk going on)
                     {"id": 10, "type": "get_board"}
The reply:           {"id": 8, "type": "ok", "board": {"mode": "active", "difficulty": 3}}
                     {"id": 8, "type": "error", "code": "invalid_value", "detail": "..."}

"id" is the browser's own number, so it can match the reply (feedback comes
over the same channel at any time). There is no talk id: a session has at
most one open talk (RECORDING or PAUSED), and the connection knows the session.

Each command also updates the session's recording (AudioService) once
TalksService has said yes: start opens it, pause and resume pause and resume
it. A dropped connection pauses the open talk through the same pause_talk
command (ConnectionService.connection_dropped), so its recording pauses too;
so does the session's board dropping (ConnectionService.board_changed), and
start and resume are refused (board_offline) until it is back.
"""

import asyncio
import json
import logging
import uuid
import weakref
from enum import StrEnum

from asgiref.sync import sync_to_async
from django.core.exceptions import ValidationError
from django.utils import timezone

from accounts.models import User
from core.models import BoardMode, Session, Talk
from core.services.TalksService import SESSION_NOT_LIVE, TALK_ALREADY_OPEN, pause_talk, resume_talk, start_talk
from live.board_comms.commands import Mode
from live.models import Connection
from live.Services.AudioService import AudioService
from live.Services.BoardService import BoardService

logger = logging.getLogger(__name__)



class Command(StrEnum):
    """The commands the channel takes, as the browser sends them in "type".
    Finishing and discarding a talk are HTTP, not here."""

    START_TALK = "start_talk"
    PAUSE_TALK = "pause_talk"
    RESUME_TALK = "resume_talk"
    SET_MODE = "set_mode"
    SET_DIFFICULTY = "set_difficulty"
    GET_BOARD = "get_board"


# The commands that change the board's settings, not a talk's state.
SETTING_COMMANDS = (Command.SET_MODE, Command.SET_DIFFICULTY, Command.GET_BOARD)


# What the speaker's phone is told (on_talk_changed) when each command worked.
TALK_EVENTS = {
    Command.START_TALK: "started",
    Command.PAUSE_TALK: "paused",
    Command.RESUME_TALK: "resumed",
}

# Error codes in the replies, next to the ones TalksService raises
# (invalid_transition, talk_already_open, session_not_live, ...).
INVALID_COMMAND = "invalid_command"
# A set_mode or set_difficulty with a value that isn't one of the choices.
INVALID_VALUE = "invalid_value"
NOT_ALLOWED = "not_allowed"
NO_OPEN_TALK = "no_open_talk"
# set_mode or set_difficulty in a session without a board.
NO_BOARD = "no_board"
# Start or resume while the session's board isn't connected: no talk is
# recorded without its stability data (BoardService.board_connected).
BOARD_OFFLINE = "board_offline"
INTERNAL_ERROR = "internal_error"


def check_difficulty(value):
    """Raises ValidationError (invalid_value) unless value is a whole number
    from 1 to 5."""
    if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 5:
        raise ValidationError("The difficulty is a whole number from 1 to 5.", code=INVALID_VALUE)


class CommandsService:
    """Runs the commands of every connection, one at a time per connection."""

    def __init__(self, audio: AudioService, boards: BoardService | None = None):
        # The recordings the commands start, pause and resume.
        self.audio = audio
        # The board gateway: which samples are stored follows the talk too.
        # None: no boards (the tests).
        self.boards = boards
        # The board's mode and difficulty when there is no board service (the tests).
        self.local_state: dict[int, tuple[Mode, int]] = {}
        # Called after a command changed a talk: on_talk_changed(session_id,
        # event, talk), with the event "started", "paused" or "resumed" and the
        # talk as the reply shows it. Also for the pauses a dropped connection
        # or board causes. None: nothing.
        self.on_talk_changed = None
        # One lock per connection, so a quick "pause, resume" runs in the order
        # it was sent: each message is handled in its own task. Weak, so a
        # closed connection's lock goes with it.
        self.locks: weakref.WeakKeyDictionary[Connection, asyncio.Lock] = weakref.WeakKeyDictionary()

    async def handle(self, connection: Connection, message: str | bytes):
        """One message from the channel: checks its shape, runs the command
        and sends the reply on the same channel."""
        try:
            data = json.loads(message)
        except (TypeError, ValueError):
            data = None
        # Only a number id is sent back: the browser matches replies to its
        # commands by it, so anything else gets null (bool is an int, but no id).
        command_id = data.get("id") if isinstance(data, dict) else None
        if not isinstance(command_id, int) or isinstance(command_id, bool):
            command_id = None

        if not isinstance(data, dict) or not isinstance(command_id, int) or data.get("type") not in Command:
            reply = {"type": "error", "code": INVALID_COMMAND,
                     "detail": f"Send JSON with a number id and a type, one of {', '.join(Command)}."}
        elif connection.kind != Connection.Kind.TRAINER_AUDIO:
            reply = {"type": "error", "code": NOT_ALLOWED,
                     "detail": "Only the trainer's connection can control the talks."}
        else:
            command = Command(data["type"])
            try:
                if command in SETTING_COMMANDS:
                    result = {"board": await self.apply_setting(connection, command, data.get("value"))}
                else:
                    result = {"talk": await self.run_command(connection, command)}
            except ValidationError as error:
                reply = {"type": "error", "code": error.code, "detail": error.messages[0]}
            except Exception:
                # Keep the channel working; the details go to the log.
                logger.exception("Command %s on %s failed", data["type"], connection)
                reply = {"type": "error", "code": INTERNAL_ERROR,
                         "detail": "Something went wrong on the server. Try again."}
            else:
                reply = {"type": "ok", **result}

        if connection.channel.readyState == "open":
            connection.channel.send(json.dumps({"id": command_id, **reply}))

    def board_state(self, board_id: int) -> tuple[Mode, int]:
        """The mode and difficulty the board is in (the board service knows
        them; without one, what was set here)."""
        if self.boards is not None:
            return self.boards.board_settings(board_id)
        return self.local_state.get(board_id, (Mode.PASSIVE, 1))

    def set_board_state(self, board_id: int, mode: Mode, difficulty: int):
        """Sends a new mode and difficulty to the board."""
        if self.boards is not None:
            self.boards.set_settings(board_id, mode, difficulty)
        else:
            self.local_state[board_id] = (mode, difficulty)

    async def apply_setting(self, connection: Connection, command: Command, value) -> dict:
        """set_mode (value "passive" or "active") or set_difficulty (value 1
        to 5, a whole number) for the board of the connection's live session,
        sent to it at once, or when it connects; get_board changes nothing.
        The two settings are refused while a talk goes on (talk_already_open):
        the talk keeps what it started with. Returns {"mode", "difficulty"} as
        the board is in now. Raises ValidationError: invalid_value,
        session_not_live, no_board or talk_already_open."""
        session_id = connection.session_id
        if command == Command.SET_MODE and value not in BoardMode.values:
            raise ValidationError("The mode is passive or active.", code=INVALID_VALUE)
        if command == Command.SET_DIFFICULTY:
            check_difficulty(value)
        session = await Session.objects.filter(pk=session_id, status=Session.Status.LIVE).values("board_id").afirst()
        if session is None:
            raise ValidationError("The session isn't live.", code=SESSION_NOT_LIVE)
        board_id = session["board_id"]
        if board_id is None:
            raise ValidationError("This session has no board.", code=NO_BOARD)
        mode, difficulty = self.board_state(board_id)
        if command != Command.GET_BOARD:
            if await Talk.objects.filter(
                    session_id=session_id, status__in=[Talk.Status.RECORDING, Talk.Status.PAUSED]).aexists():
                raise ValidationError("The board can't change while a talk is going on.", code=TALK_ALREADY_OPEN)
            if command == Command.SET_MODE:
                mode = Mode[value.upper()]
            else:
                difficulty = value
            self.set_board_state(board_id, mode, difficulty)
        return {"mode": mode.name.lower(), "difficulty": difficulty}

    async def run_command(self, connection: Connection, command: Command) -> dict:
        """Runs the command for the connection, after any command of the same
        connection still running, and returns the talk as the reply shows it.
        Raises ValidationError when TalksService says no. Used by handle() and
        by ConnectionService (a dropped connection pauses the talk).

        The recording follows only once the talk has changed, so a refused
        command leaves it as it was. It is changed here, on the event loop,
        not in apply_command: that runs in a worker thread, and the recordings
        belong to the loop (AudioService.read writes them)."""
        async with self.locks.setdefault(connection, asyncio.Lock()):
            if (self.boards is not None and command in (Command.START_TALK, Command.RESUME_TALK)
                    and self.boards.board_connected(connection.session_id) is False):
                raise ValidationError("The board isn't connected. Wait until it is back, then try again.",
                                      code=BOARD_OFFLINE)
            talk = await sync_to_async(self.apply_command)(connection, command)
            recording = self.audio.recordings.get(connection.session_id)
            if self.boards is not None:
                if command in (Command.START_TALK, Command.RESUME_TALK):
                    self.boards.start_recording(connection.session_id, uuid.UUID(talk["id"]), timezone.now())
                elif command == Command.PAUSE_TALK:
                    self.boards.pause_recording(connection.session_id, timezone.now())
            if command == Command.START_TALK:
                self.audio.start_recording(connection.session_id, uuid.UUID(talk["id"]))
            elif command == Command.PAUSE_TALK:
                if recording is not None:
                    recording.pause()
            elif command == Command.RESUME_TALK:
                if recording is not None:
                    recording.resume(timezone.now())
                else:
                    # None after a live restart: the talk carries on in its file.
                    self.audio.start_recording(connection.session_id, uuid.UUID(talk["id"]))
            if self.on_talk_changed is not None:
                self.on_talk_changed(connection.session_id, TALK_EVENTS[command], talk)
            return talk

    def apply_command(self, connection: Connection, command: Command) -> dict:
        """run_command's database part, through TalksService (synchronous: the
        ORM). Start needs no talk (TalksService refuses a second open one);
        every other command acts on the session's open talk, so that is
        checked first, then which command it is. Anything that isn't a command
        is refused, so a command added to Command without a branch here can't
        run as another one."""
        trainer = User.objects.get(pk=connection.user_id)
        if command == Command.START_TALK:
            # What the board is in now goes into the talk.
            board_id = Session.objects.values_list("board_id", flat=True).get(pk=connection.session_id)
            mode, difficulty = self.board_state(board_id) if board_id is not None else (Mode.PASSIVE, 1)
            talk = start_talk(trainer, connection.session_id, mode.name.lower(), difficulty)
        else:
            # At most one per session: RECORDING or PAUSED.
            open_talk = Talk.objects.filter(
                session_id=connection.session_id,
                status__in=[Talk.Status.RECORDING, Talk.Status.PAUSED]).first()
            if open_talk is None:
                raise ValidationError("There is no talk going on.", code=NO_OPEN_TALK)
            if command == Command.PAUSE_TALK:
                talk = pause_talk(trainer, open_talk.id)
            elif command == Command.RESUME_TALK:
                talk = resume_talk(trainer, open_talk.id)
            else:
                raise ValidationError(f"Unknown command: {command}.", code=INVALID_COMMAND)

        # Its place in the session, 1 to n, as on the session page and in the
        # API: discarded talks count too, so a talk keeps its number.
        number = Talk.objects.filter(session_id=connection.session_id, started_at__lte=talk.started_at).count()
        return {"id": str(talk.id), "number": number, "status": talk.status}
