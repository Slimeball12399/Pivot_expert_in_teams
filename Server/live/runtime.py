"""The live process's one of each service, built from settings when the
process starts. The views use them; the shutdown closes them (close()).

One of each per process, so the live process must run with exactly one
uvicorn worker: a second worker would have its own, empty, connections.
"""

from django.conf import settings
from django.utils import timezone

from live.models import Connection
from live.Services.AudioService import AudioService
from live.Services.BoardService import BoardService
from live.Services.CommandsService import CommandsService
from live.Services.ConnectionService import ConnectionService
from live.Services.FeedbackService import FeedbackService
from live.Services.StabilityLiveService import StabilityLiveService
from live.Services.VoiceLiveService import VoiceLiveService

AUDIO = AudioService(settings.FILES_DIR)
# The board gateway (TCP + UDP); started with the process.
BOARDS = BoardService(
    tcp_port=settings.BOARD_TCP_PORT, udp_port=settings.BOARD_UDP_PORT,
    allow_insecure=settings.BOARD_ALLOW_INSECURE)
COMMANDS = CommandsService(AUDIO, BOARDS)
CONNECTIONS = ConnectionService(
    ice_servers=settings.RTC_ICE_SERVERS, commands=COMMANDS, audio=AUDIO,
    turn_secret=settings.TURN_SECRET, relay_only=settings.RTC_RELAY_ONLY,
    reconnect_timeout=settings.LIVE_RECONNECT_SECONDS)
# What the two live services share (sending, saving, the talk's start and
# speaker), and the ended talks' final results.
FEEDBACK = FeedbackService(CONNECTIONS.connections, interval=settings.LIVE_FEEDBACK_SECONDS)


def talk_changed(session_id, event, talk):
    """A talk started, paused or resumed: the speaker's phone is told (the
    trainer's screen made the change, or has its own reply)."""
    FEEDBACK.send(session_id, {"type": "talk", "event": event, "talk": talk,
                               "at": timezone.now().isoformat()},
                  kinds=(Connection.Kind.SPEAKER_FEEDBACK,))


COMMANDS.on_talk_changed = talk_changed
# The live voice windows: each talk's clock is checked after every frame
# AudioService writes (on_written).
VOICE = VoiceLiveService(
    AUDIO, FEEDBACK, interval=settings.LIVE_FEEDBACK_SECONDS,
    min_seconds=settings.LIVE_FEEDBACK_MIN_SECONDS)
AUDIO.on_written = VOICE.audio_written
# The live stability windows: every 5 s of a recorded stretch, from the
# samples the board gateway stores.
STABILITY = StabilityLiveService(FEEDBACK)
BOARDS.on_samples = STABILITY.add_samples


async def session_closed(session_id):
    """A session finished: its voice tool process ends,
    and its board stops streaming."""
    await VOICE.close_session(session_id)
    await BOARDS.end_session(session_id)


CONNECTIONS.on_session_closed = session_closed
# Each board LIVE packet's newest sample straight to its session's trainer (the "board" channel).
BOARDS.on_live = CONNECTIONS.send_board_sample
# The board dropping or coming back: the talk pauses, the trainer's screen is told.
BOARDS.on_board_change = CONNECTIONS.board_changed
CONNECTIONS.board_state = BOARDS.board_connected


async def close():
    """The process stops: the live windows, the open connections, then the
    recordings. The recordings' files stay, so their talks can go on after a
    restart."""
    await BOARDS.close()
    await VOICE.close()
    await STABILITY.close()
    await FEEDBACK.close()
    for timeout in CONNECTIONS.timeouts.values():
        timeout.cancel()
    CONNECTIONS.timeouts.clear()
    for connection in list(CONNECTIONS.connections.values()):
        await connection.close()
    CONNECTIONS.connections.clear()
    AUDIO.close()
