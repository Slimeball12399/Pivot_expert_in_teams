"""The live process's one AudioService, BoardService, CommandsService, ConnectionService and FeedbackService,
built from settings when the process starts. The views (live/views.py) use
them; the shutdown in pivot/live_asgi.py closes them (close()).

One of each per process, so the live process must run with exactly one
uvicorn worker: a second worker would have its own, empty, connections.
"""

from django.conf import settings

from live.Services.AudioService import AudioService
from live.Services.BoardService import BoardService
from live.Services.CommandsService import CommandsService
from live.Services.ConnectionService import ConnectionService
from live.Services.FeedbackService import FeedbackService

AUDIO = AudioService(settings.FILES_DIR)
# The board gateway (TCP + UDP); started by pivot/live_asgi.py.
BOARDS = BoardService(
    tcp_port=settings.BOARD_TCP_PORT, udp_port=settings.BOARD_UDP_PORT,
    allow_insecure=settings.BOARD_ALLOW_INSECURE)
COMMANDS = CommandsService(AUDIO, BOARDS)
CONNECTIONS = ConnectionService(
    ice_servers=settings.RTC_ICE_SERVERS, commands=COMMANDS, audio=AUDIO,
    turn_secret=settings.TURN_SECRET, relay_only=settings.RTC_RELAY_ONLY,
    reconnect_timeout=settings.LIVE_RECONNECT_SECONDS)
# The live voice windows: each talk's clock is checked after every frame
# AudioService writes (on_written).
FEEDBACK = FeedbackService(
    AUDIO, CONNECTIONS.connections, interval=settings.LIVE_FEEDBACK_SECONDS,
    min_seconds=settings.LIVE_FEEDBACK_MIN_SECONDS)
AUDIO.on_written = FEEDBACK.audio_written


async def session_closed(session_id):
    """A session finished: its tool process (FeedbackService's runner) ends,
    and its board stops streaming."""
    await FEEDBACK.close_session(session_id)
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
    await FEEDBACK.close()
    for timeout in CONNECTIONS.timeouts.values():
        timeout.cancel()
    CONNECTIONS.timeouts.clear()
    for connection in list(CONNECTIONS.connections.values()):
        await connection.close()
    CONNECTIONS.connections.clear()
    AUDIO.close()
