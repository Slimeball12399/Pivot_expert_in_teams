"""The live process's objects. Not database models: a WebRTC connection, a
board's connection and a talk's recording only exist in the live process's
memory (ConnectionService, BoardService and AudioService own them, see
Services/), so they are plain classes, and there is nothing to migrate."""

import asyncio
import os
import uuid
from collections import deque
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path

from aiortc import RTCDataChannel, RTCPeerConnection
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class Connection:
    """One peer connection of a session, and what the live process knows
    about it. Its methods only change the connection itself; ConnectionService
    decides when (who may connect, answer, replace or close it)."""

    class Kind(StrEnum):
        TRAINER_AUDIO = "TRAINER_AUDIO"  # the trainer's browser: mic in, feedback out
        SPEAKER_FEEDBACK = "SPEAKER_FEEDBACK"  # the speaker's phone: feedback out only (later)

    class State(StrEnum):
        WAITING_FOR_ANSWER = "WAITING_FOR_ANSWER"  # offer made, no answer yet
        CONNECTING = "CONNECTING"  # answer set, ICE and DTLS still running
        CONNECTED = "CONNECTED"
        DISCONNECTED = "DISCONNECTED"  # dropped; the browser is expected to reconnect

    def __init__(self, session_id: uuid.UUID, user_id: uuid.UUID, kind: Kind,
                 peer: RTCPeerConnection, channel: RTCDataChannel, now: datetime):
        self.session_id = session_id
        # The only user who may answer this connection's offer.
        self.user_id = user_id
        self.kind = kind
        self.peer = peer
        # "control": talk commands in, feedback out.
        self.channel = channel
        # "board" (the trainer's connection only): the board's live samples
        # out, unordered and never resent, so a lost one is simply replaced
        # by the next and never holds the others (or "control") up.
        self.board_channel: RTCDataChannel | None = None
        self.state = Connection.State.WAITING_FOR_ANSWER
        self.created_at = now
        # The first time it connected, and the last time it dropped.
        self.connected_at: datetime | None = None
        self.disconnected_at: datetime | None = None
        # Throws the offer away when it isn't connected in time; cancelled once it is.
        self.expiry: asyncio.Task | None = None
        # Reads the trainer's audio track (AudioService.read), while it lasts.
        self.audio_task: asyncio.Task | None = None

    @property
    def key(self) -> tuple[uuid.UUID, Kind]:
        """Its place in ConnectionService.connections: one per session and kind."""
        return (self.session_id, self.kind)

    def mark_answered(self):
        """The browser's answer is being set: no second one is accepted."""
        self.state = Connection.State.CONNECTING

    def mark_connected(self, now: datetime):
        """ICE and DTLS are through: it carries data, and the offer no longer expires."""
        self.state = Connection.State.CONNECTED
        self.connected_at = self.connected_at or now
        if self.expiry is not None:
            self.expiry.cancel()

    def mark_disconnected(self, now: datetime):
        """The connection was lost (aiortc reports "failed"); the peer can't
        recover, the browser asks for a new offer."""
        self.state = Connection.State.DISCONNECTED
        self.disconnected_at = now

    async def close(self):
        """Stops the expiry and the audio reading, and closes the peer (media
        and data channel). The session's recording stays: a reconnect goes on
        writing into it."""
        if self.expiry is not None:
            self.expiry.cancel()
        if self.audio_task is not None:
            self.audio_task.cancel()
        await self.peer.close()

    def __str__(self):
        return f"Connection {self.kind} of session {self.session_id} {self.state}"


class Recording:
    """One talk's audio as the live process receives it: raw PCM appended to
    a file and, for the live voice windows, the audio not analysed yet (the
    next chunk) in memory, with the results of the chunks analysed so far
    (FeedbackService). Its methods only change the recording itself;
    AudioService decides when (which talk, when to start, pause and finish).

    The file is raw PCM, 16-bit little-endian, mono, at the AudioService's
    rate, with no header: append-only, so a restart of the live process loses
    at most what wasn't synced yet. A WAV header goes on when the talk is done.
    """

    class State(StrEnum):
        RECORDING = "RECORDING"  # frames are written
        PAUSED = "PAUSED"  # frames are read and dropped: paused time isn't recorded

    def __init__(self, talk_id: uuid.UUID, path: Path, window_bytes: int, now: datetime):
        self.talk_id = talk_id
        self.path = path
        # Append: a talk that goes on after a restart continues the same file.
        self.file = path.open("ab")
        self.state = Recording.State.RECORDING
        # When it started or last resumed (UTC): the clock the live voice
        # windows go by (FeedbackService.audio_written), and how many of its
        # 5 s marks have passed since then.
        self.resumed_at = now
        self.marks_taken = 0
        # The audio since the last chunk was taken (take_chunk): (receive
        # time, PCM) per frame, oldest first, at most window_bytes of PCM in
        # total (only reached when marks are skipped for a long time).
        self.window: deque[tuple[datetime, bytes]] = deque()
        self.window_bytes = window_bytes
        self.buffered_bytes = 0
        # The analysed chunks of the live window, oldest first: an unsaved
        # PartialVoiceResult each, about one window long together (add_chunk).
        self.chunks: deque = deque()
        # When the last frame was written (UTC): where a pause after a drop
        # really started.
        self.last_frame_at: datetime | None = None
        # When the file was last synced to the disk.
        self.synced_at = now

    def write(self, pcm: bytes, now: datetime):
        """Appends a frame's PCM to the file and the window, dropping the
        oldest frames from the window past window_bytes. Nothing while paused."""
        if self.state != Recording.State.RECORDING:
            return
        self.file.write(pcm)
        self.window.append((now, pcm))
        self.buffered_bytes += len(pcm)
        while self.buffered_bytes > self.window_bytes:
            self.buffered_bytes -= len(self.window.popleft()[1])
        self.last_frame_at = now

    def pause(self):
        """Stops writing. The audio and the chunks are emptied: no window may
        hold audio from both sides of a pause."""
        self.state = Recording.State.PAUSED
        self.window.clear()
        self.buffered_bytes = 0
        self.chunks.clear()

    def resume(self, now: datetime):
        """Writes again, into the same file; the window fills up from empty
        and the live windows' clock starts again from `now`."""
        self.state = Recording.State.RECORDING
        self.resumed_at = now
        self.marks_taken = 0

    def take_chunk(self) -> tuple[datetime, bytes] | None:
        """The audio since the last chunk was taken, as the next chunk to
        analyse: when its first frame arrived (UTC) and its PCM. The memory
        starts empty again. None while there is none."""
        if not self.window:
            return None
        chunk = (self.window[0][0], b"".join(pcm for _, pcm in self.window))
        self.window.clear()
        self.buffered_bytes = 0
        return chunk

    def add_chunk(self, chunk, window: timedelta):
        """Adds an analysed chunk (a PartialVoiceResult) to the live window,
        then drops the oldest ones while the others still cover `window`: the
        chunks kept are `window` long, up to one chunk more."""
        self.chunks.append(chunk)
        while (len(self.chunks) > 1 and
               sum((kept.window_length for kept in list(self.chunks)[1:]), timedelta()) >= window):
            self.chunks.popleft()

    def flush(self, now: datetime) -> int:
        """Hands what was written to the operating system and returns the
        file descriptor, for AudioService to fsync outside the event loop."""
        self.file.flush()
        self.synced_at = now
        return self.file.fileno()

    def close(self):
        """Flushes, syncs and closes the file (the talk is done, or the live
        process stops)."""
        self.file.flush()
        os.fsync(self.file.fileno())
        self.file.close()

    def __str__(self):
        return f"Recording of talk {self.talk_id} {self.state}"


class BoardConnection:
    """One board's connection to the gateway: its TCP connection, open for as
    long as the board is on, and what the UDP side needs to accept its LIVE
    packets. Made after a valid HELLO; its methods only change the connection
    itself, BoardService decides when. See live/board_comms/BoardComms.md."""

    def __init__(self, board_id: int, token: str, boot_id: int, firmware: int,
                 writer: asyncio.StreamWriter, live_key: bytes, now: datetime):
        # The board's number (Board.id, device_id on the wire).
        self.board_id = board_id
        # The board's token, decrypted once at HELLO, for the signed packets.
        self.token = token
        # Changes on every reboot of the board; every packet must carry it.
        self.boot_id = boot_id
        self.firmware = firmware
        self.writer = writer
        # Sent in STATE; LIVE packets are encrypted with it (secure mode).
        # Zeros and unused in bench mode (BOARD_ALLOW_INSECURE).
        self.live_key = live_key
        self.aesgcm = AESGCM(live_key)
        # Whether the last STATE turned streaming on: only then does the
        # board send BATCH and LIVE, and only then are LIVE packets accepted.
        self.streaming = False
        # The live session the board streams for (Session.id), while there is one.
        self.session_id: uuid.UUID | None = None
        self.connected_at = now
        # The last sample number ACKed, and the newest LIVE packet accepted
        # (its counter in secure mode, its last sample number in bench mode),
        # so an old packet sent again is dropped.
        self.last_acked_seq = -1
        self.last_live = -1
        # LIVE packets since the last line in the log, and when that was (monotonic).
        self.live_packets = 0
        # Of those, how many reached the session's screen (the "board" channel open).
        self.live_sent = 0
        self.live_logged_at = 0.0
        # Sends PING and STATUS_REQ while the connection is open.
        self.keep_alive: asyncio.Task | None = None

    def send(self, frame: bytes):
        """Queues a whole frame (protocol.encode_frame) on the TCP connection."""
        if not self.writer.is_closing():
            self.writer.write(frame)

    def close(self):
        """Stops the keep-alive and closes the TCP connection."""
        if self.keep_alive is not None:
            self.keep_alive.cancel()
        self.writer.close()

    def __str__(self):
        return f"Board {self.board_id} (boot {self.boot_id:#010x})"
