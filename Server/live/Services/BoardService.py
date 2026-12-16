"""The board gateway: the boards' TCP and UDP connections, kept in memory only.

TCP (one connection per board, open while the board is on):
  NONCE -> HELLO (checked with the board's token) -> STATE, then PING and
  STATUS_REQ to keep it open, BATCH frames in and ACKs out, events in.
UDP (one socket for every board): LIVE packets, accepted only from a board
  that is connected over TCP, with its boot_id, signed (bench) or encrypted
  with the live key from STATE (secure), and newer than the last one.

Sessions and talks:
  A session starting (its trainer's connection) turns
  its board's streaming on, ending it
  off: LIVE packets flow for the whole session. A board that connects while
  its session is live streams straight away; otherwise it connects with
  streaming off.
  BATCH samples are stored only while a talk
  records: starting or resuming a talk opens a stretch, pausing or ending it
  closes it. A sample is
  stored when its time, the board's clock, falls inside a stretch: a BATCH
  arrives seconds late, so the time it arrives says nothing. The rest is
  ACKed without being stored.
  A closed stretch (pause, talk end) still waits for the samples the board
  hasn't sent yet: it is forgotten once a BATCH reaches past its end (all its
  samples are then stored), or after CLOSING_SECONDS if none comes. A session
  that ends stops streaming at once, but keeps its board until its last
  stretch is done the same way, so the board's last BATCH is still stored.
  The stretches are kept in memory only: after a live restart, samples are
  stored again from the next start or resume.
  A board that drops (TCP closed, or silent for SILENT_SECONDS) during a live
  session: on_board_change(session id, False) (ConnectionService pauses the
  talk and tells the trainer's screen), and True once it is back. While it is
  away, and for CLOSING_SECONDS after it is back, closed stretches (and an
  ended session) wait for it instead of being forgotten, at most
  OFFLINE_KEEP_SECONDS after they closed: the board keeps what it couldn't
  send (20 s of samples) and sends it once it reconnects.
Board.status (online, in_session, offline) is set here only: on HELLO and
on every STATUS frame (in_session while the board streams for a session, from
the frame's stream_on, else online), when a session on it starts or ends,
offline on disconnect, and every board offline when the gateway starts (none
is connected yet). Django offers the online boards when a session starts.
Commands and settings: send_command asks a connected board to CALIBRATE or
CLEAR_FAULT and waits for its CMD_RESULT. Both are refused while the board
streams for a live session, so a calibration never runs in the middle of a talk. A calibration that ends well
saves Board.calibrated_at when its CALIBRATION_RESULT comes in. The trainer's
mode (passive or active) and difficulty (1 to 5, in both modes: it sets how much power the actuators get)
are the board's own, set between talks on the live screen. Nothing is saved:
the board says what it is in (every sample carries its mode and difficulty,
learned in handle_live), and what is sent to it is kept (set_settings), so STATE
goes out with them when it connects, when a session starts and the moment they
change. A talk copies them when it starts.
LIVE packets: each one's newest sample goes to the session's trainer
(on_live: ConnectionService's "board" data channel, for the dart chart), and
once a second per board a line goes to the log. See the board comms design
document for the design and what comes next.

The gateway itself only speaks plain TCP: TLS is done by NGINX in front of
it (on the VPS), which passes the connection on. Secure or bench is one
switch for the whole server, BOARD_ALLOW_INSECURE: off, only secure boards
may connect (through NGINX's TLS); on, only bench boards (plain TCP, for
local testing). One instance per live process, started and stopped with it.
"""

import asyncio
import logging
import os
import struct
import time
import uuid
from datetime import UTC, datetime, timedelta

from asgiref.sync import sync_to_async

from django.core.exceptions import ValidationError
from django.utils import timezone

from core.models import Board, Session
from telemetry.TelemetryService import store_samples
from live.board_comms import protocol
from live.board_comms.commands import Command, Event, Mode, OpState, Reason
from live.board_comms.protocol import FrameType, HelloFlag, PacketType, ProtocolError
from live.models import BoardConnection

logger = logging.getLogger(__name__)

# Seconds a board has for HELLO after connecting.
HELLO_TIMEOUT = 10
# Every this many seconds a PING; the board gives up on a server silent for 15 s.
PING_SECONDS = 5
# Every this many PINGs also a STATUS_REQ (the alive poll).
STATUS_EVERY = 6
# A board silent this long is taken as gone (it PONGs every PING).
SILENT_SECONDS = 20
# The board's clock counts microseconds since the Unix epoch (UTC).
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
# What STATE asks for.
BATCH_INTERVAL_MS = 2000
# How long a closed stretch (or an ended session) waits for the board's next
# BATCH before it is forgotten anyway: more than two batch intervals.
CLOSING_SECONDS = 5
# How long a closed stretch (or an ended session) waits for a board that is
# away: longer than the board can keep samples it couldn't send (20 s).
OFFLINE_KEEP_SECONDS = 30
SAMPLE_RATE_HZ = 100
# How long a command waits for the board's CMD_RESULT, seconds. A calibration
# is only accepted by then: it goes on for as long as the person tilts the
# board, and ends with its own CALIBRATION_RESULT.
COMMAND_TIMEOUT_SECONDS = 5
# Error codes (ValidationError.code) of the commands. A refusal by the board
# has the code of its Reason, lower case (busy, invalid_state, ...).
BOARD_NOT_CONNECTED = "board_offline"
BOARD_IN_SESSION = "board_in_session"
COMMAND_TIMEOUT = "command_timeout"


class BoardService:
    def __init__(self, tcp_port: int, udp_port: int, allow_insecure: bool):
        self.tcp_port = tcp_port
        self.udp_port = udp_port
        self.allow_insecure = allow_insecure
        # The connected boards, by number. The UDP side only accepts packets
        # from boards in here.
        self.boards: dict[int, BoardConnection] = {}
        # The live sessions and their board's number, connected or not (so a
        # board that connects later still streams for its session).
        self.session_boards: dict[uuid.UUID, int] = {}
        # Each live session's recorded stretches: [talk id, start, end or
        # None while recording], UTC. Samples inside one are stored. A closed
        # one stays until the board has sent all its samples.
        self.stretches: dict[uuid.UUID, list[list]] = {}
        # Sessions that ended but wait for their board's last BATCH.
        self.ending: set[uuid.UUID] = set()
        # Awaited with (session id, connected) when a live session's board drops
        # (False) or is back (True): pauses the talk and tells the screen. None: nothing.
        self.on_board_change = None
        # Called with (session id, talk id, stretch start, samples) after each
        # BATCH is stored, for each recorded stretch it has samples of: the live
        # stability windows. None: nothing.
        self.on_samples = None
        # Called with (session id, sample) for each LIVE packet of a board
        # streaming for a session: its newest sample, for the trainer's screen.
        # None: nothing.
        self.on_live = None
        # The commands waiting for their CMD_RESULT, by (board number,
        # cmd_id): each a future that gets (ok, reason).
        self.pending: dict[tuple[int, int], asyncio.Future] = {}
        # The mode and difficulty each board is in (kept in memory, nothing saved):
        # from what the board says in its samples, and what was sent to it.
        self.state: dict[int, tuple[Mode, int]] = {}
        # The next cmd_id. The board answers a cmd_id it has seen again from
        # its memory, without running it, so a restart of this process must not
        # start at the same number: it starts from the clock.
        self.next_cmd_id = int(time.time()) & 0xFFFFFFFF
        self.tcp_server: asyncio.Server | None = None
        self.udp_transport: asyncio.DatagramTransport | None = None

    # --- Start and stop ---

    async def start(self):
        """Opens the TCP server and the UDP socket, on every interface. Every
        board is offline first: none is connected to this process yet, and a
        status left from a live process that stopped or crashed is stale."""
        await Board.objects.exclude(status=Board.Status.OFFLINE).aupdate(status=Board.Status.OFFLINE)
        self.tcp_server = await asyncio.start_server(self.handle_tcp, "0.0.0.0", self.tcp_port)
        service = self

        class LivePackets(asyncio.DatagramProtocol):
            def datagram_received(self, data, address):
                service.handle_live(data, address)

        self.udp_transport, _ = await asyncio.get_running_loop().create_datagram_endpoint(
            LivePackets, local_addr=("0.0.0.0", self.udp_port))
        logger.info("Board gateway on TCP %s and UDP %s, %s", self.tcp_port, self.udp_port,
                    "bench boards only" if self.allow_insecure else "secure boards only (TLS by NGINX)")

    async def close(self):
        """Closes every board's connection, then the TCP server and the UDP socket.
        The connected boards are set offline first, in one go: the process is
        stopping, so their connections' own cleanup may not get to run."""
        if self.boards:
            await Board.objects.filter(id__in=list(self.boards)).aupdate(
                last_online_at=timezone.now(), status=Board.Status.OFFLINE)
        for connection in list(self.boards.values()):
            connection.close()
        self.boards.clear()
        if self.udp_transport is not None:
            self.udp_transport.close()
        if self.tcp_server is not None:
            self.tcp_server.close()
            await self.tcp_server.wait_closed()

    # --- TCP ---

    async def handle_tcp(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        """One board's TCP connection, from connecting to closing: the
        handshake, then frames until the connection ends."""
        address = writer.get_extra_info("peername")
        connection = None
        try:
            # Handshake: our nonce, the board's signed HELLO, our STATE.
            nonce = os.urandom(protocol.NONCE_LENGTH)
            writer.write(protocol.encode_frame(FrameType.NONCE, nonce))
            await writer.drain()
            frame_type, payload = await asyncio.wait_for(protocol.read_frame(reader), HELLO_TIMEOUT)
            if frame_type != FrameType.HELLO:
                raise ProtocolError(f"Expected HELLO, got frame type {frame_type}.")
            board = await Board.objects.filter(id=protocol.read_hello_id(payload)).afirst()
            if board is None:
                raise ProtocolError(f"Unknown board {protocol.read_hello_id(payload)}.")
            token = board.token
            board_id, boot_id, firmware, flags = protocol.check_hello(token, nonce, payload)
            # The board's build must match the server's one switch (BOARD_ALLOW_INSECURE).
            if (HelloFlag.BENCH in flags) != self.allow_insecure:
                raise ProtocolError("Bench board, but BOARD_ALLOW_INSECURE is off." if HelloFlag.BENCH in flags
                                    else "Secure board, but the server runs in bench mode.")

            now = timezone.now()
            live_key = (bytes(protocol.LIVE_KEY_LENGTH) if self.allow_insecure
                        else os.urandom(protocol.LIVE_KEY_LENGTH))
            connection = BoardConnection(board_id, token, boot_id, firmware, writer, live_key, now)
            # A board that connects again (a reboot, a dropped Wi-Fi) replaces its old connection.
            old = self.boards.get(board_id)
            if old is not None:
                logger.info("%s replaces its old connection", connection)
                old.close()
            self.boards[board_id] = connection

            # Streaming straight away if its session is live, else not until it
            # starts. A session that ended while it was away still gets the
            # samples it sends again (its last stretches), without streaming.
            sessions = [session_id for session_id, board in self.session_boards.items() if board == board_id]
            live_sessions = [session_id for session_id in sessions if session_id not in self.ending]
            connection.session_id = (live_sessions or sessions or [None])[0]
            connection.streaming = bool(live_sessions)
            mode, difficulty = self.board_settings(board_id)
            connection.send(protocol.encode_frame(FrameType.STATE, protocol.STATE.pack(
                int(connection.streaming), BATCH_INTERVAL_MS, SAMPLE_RATE_HZ, mode,
                difficulty, live_key)))
            await writer.drain()
            # Only now, with the handshake done (STATE is out), is the board
            # online: a board that fails before this never shows as online.
            await Board.objects.filter(id=board_id).aupdate(
                firmware_version=firmware, last_online_at=now,
                status=Board.Status.IN_SESSION if connection.streaming else Board.Status.ONLINE)
            connection.keep_alive = asyncio.create_task(self.keep_alive(connection))
            if connection.streaming and self.on_board_change is not None:
                await self.on_board_change(connection.session_id, True)
            logger.info("%s connected from %s, firmware %#06x, %s; STATE sent (%s)",
                        connection, address[0], firmware, ", ".join(flag.name for flag in HelloFlag if flag in flags) or "no flags",
                        f"streaming for session {connection.session_id}" if connection.streaming else "not streaming")

            while True:
                frame_type, payload = await asyncio.wait_for(protocol.read_frame(reader), SILENT_SECONDS)
                await self.handle_frame(connection, frame_type, payload)
                await writer.drain()
        except (ValueError, struct.error, asyncio.IncompleteReadError, asyncio.TimeoutError,
                ConnectionError, OSError) as error:
            # ValueError: ProtocolError, or a number outside the protocol's enums.
            logger.info("Board connection from %s closed: %s", address[0] if address else "?",
                        str(error) or type(error).__name__)
        except Exception:
            logger.exception("Board connection from %s failed", address[0] if address else "?")
        finally:
            # Offline first, before anything else: the moment the connection
            # breaks, the board can't be offered for a session any more. Only
            # if it is still the current one (not replaced by a newer connection).
            if connection is not None:
                # Commands still waiting for this connection's board get no answer now.
                for (board_id, cmd_id), waiting in list(self.pending.items()):
                    if board_id == connection.board_id and not waiting.done():
                        waiting.set_exception(ConnectionError("The board disconnected."))
            if connection is not None and self.boards.get(connection.board_id) is connection:
                del self.boards[connection.board_id]
                await Board.objects.filter(id=connection.board_id).aupdate(
                    last_online_at=timezone.now(), status=Board.Status.OFFLINE)
                # Its live sessions: the talk pauses, the screen is told.
                if self.on_board_change is not None:
                    for session_id, board_id in list(self.session_boards.items()):
                        if board_id == connection.board_id and session_id not in self.ending:
                            try:
                                await self.on_board_change(session_id, False)
                            except Exception:
                                logger.exception("Telling session %s its board dropped failed", session_id)
            writer.close()
            if connection is not None:
                connection.close()
                logger.info("%s disconnected", connection)

    async def handle_frame(self, connection: BoardConnection, frame_type: int, payload: bytes):
        """One frame from a registered board."""
        if frame_type == FrameType.BATCH:
            packet_type, _, device_id, boot_id = protocol.read_packet_header(payload)
            if packet_type != PacketType.BATCH or (device_id, boot_id) != (connection.board_id, connection.boot_id):
                raise ProtocolError("BATCH for another board or boot.")
            samples = protocol.decode_signed(connection.token, payload)
            if samples:
                # Only the samples measured while a talk recorded (their own
                # time, not when the BATCH arrived).
                stretches = self.stretches.get(connection.session_id, [])
                recorded = [
                    sample for sample in samples
                    if any(start <= EPOCH + timedelta(microseconds=sample.t_us) and
                           (end is None or EPOCH + timedelta(microseconds=sample.t_us) < end)
                           for _, start, end in stretches)]
                if recorded:
                    await sync_to_async(store_samples)(connection.session_id, connection.board_id, recorded)
                    # The live stability windows: each stretch's own samples.
                    if self.on_samples is not None:
                        for talk_id, start, end in stretches:
                            own = [sample for sample in recorded
                                   if start <= EPOCH + timedelta(microseconds=sample.t_us)
                                   and (end is None or EPOCH + timedelta(microseconds=sample.t_us) < end)]
                            if own:
                                self.on_samples(connection.session_id, talk_id, start, own)
                logger.info("%s BATCH: %d samples, seq %d to %d, %d stored", connection,
                            len(samples), samples[0].seq, samples[-1].seq, len(recorded))
                # The board sends in order, so a closed stretch that ends before
                # this BATCH's last sample has all its samples stored now.
                last_time = EPOCH + timedelta(microseconds=samples[-1].t_us)
                stretches[:] = [stretch for stretch in stretches if stretch[2] is None or stretch[2] > last_time]
                if connection.session_id in self.ending and not stretches:
                    self.finish_session(connection.session_id)
                # Only after storing: an ACK lets the board forget the samples.
                connection.last_acked_seq = samples[-1].seq
                connection.send(protocol.encode_frame(
                    FrameType.ACK, protocol.ACK.pack(connection.boot_id, connection.last_acked_seq)))
        elif frame_type == FrameType.PONG:
            t1, _, _ = protocol.PONG.unpack(payload)
            logger.debug("%s PONG, round trip %.1f ms", connection, (time.time_ns() // 1000 - t1) / 1000)
        elif frame_type == FrameType.STATUS:
            (_, op_state, fault, uptime, rssi, stream_on, unacked, last_acked, free_heap, firmware) = \
                protocol.STATUS.unpack(payload)
            logger.info("%s STATUS: %s, fault %d, up %d s, Wi-Fi %d dBm, %s, %d unacked, %d KB free",
                        connection, OpState(op_state).name, fault, uptime, rssi,
                        "streaming" if stream_on else "not streaming", unacked, free_heap)
            # The board's own word on whether it streams for a session.
            await self.set_status(connection.board_id,
                                  Board.Status.IN_SESSION if stream_on else Board.Status.ONLINE)
        elif frame_type == FrameType.EVENT:
            t_us, seq, event = protocol.EVENT.unpack_from(payload)
            args = payload[protocol.EVENT.size:]
            if event == Event.STATE_CHANGED:
                old, new = protocol.EVENT_STATE_CHANGED.unpack(args)
                logger.info("%s state %s -> %s", connection, OpState(old).name, OpState(new).name)
            elif event == Event.CMD_RESULT:
                cmd_id, ok, reason = protocol.EVENT_CMD_RESULT.unpack(args)
                logger.info("%s command %d: %s", connection, cmd_id, "ok" if ok else Reason(reason).name)
                waiting = self.pending.get((connection.board_id, cmd_id))
                if waiting is not None and not waiting.done():
                    waiting.set_result((bool(ok), reason))
            elif event == Event.CALIBRATION_RESULT:
                ok, reason, roll, pitch = protocol.EVENT_CALIBRATION_RESULT.unpack(args)
                logger.info("%s calibration %s, roll offset %+.2f, pitch offset %+.2f", connection,
                            "done" if ok else f"failed ({Reason(reason).name})", roll / 100, pitch / 100)
                if ok:
                    await Board.objects.filter(id=connection.board_id).aupdate(calibrated_at=timezone.now())
            elif event == Event.FAULT:
                (code,) = protocol.EVENT_FAULT.unpack(args)
                logger.warning("%s FAULT %d", connection, code)
            else:
                logger.info("%s unknown event %d", connection, event)
        else:
            logger.info("%s unexpected frame type %s", connection, frame_type)

    # --- Sessions and talks ---

    async def start_session(self, session_id: uuid.UUID):
        """A session went live (its trainer connected): its board streams for
        it, now or as soon as it connects. Again for the same session (a
        reconnect) changes nothing. A session without a board: nothing."""
        board_id = await Session.objects.filter(id=session_id).values_list("board_id", flat=True).afirst()
        if board_id is None:
            logger.info("Session %s has no board: no stability data", session_id)
            return
        self.ending.discard(session_id)
        self.session_boards[session_id] = board_id
        self.stretches.setdefault(session_id, [])
        connection = self.boards.get(board_id)
        if connection is not None and (connection.session_id != session_id or not connection.streaming):
            connection.session_id = session_id
            self.set_streaming(board_id, True, *self.board_settings(board_id))
            await self.set_status(board_id, Board.Status.IN_SESSION)

    async def end_session(self, session_id: uuid.UUID):
        """The session ended: its board stops streaming now, and an open
        stretch closes. The board and the session stay linked until the
        board's last BATCH has stored the stretches (finish_session), at most
        CLOSING_SECONDS (longer while the board is away, see keep_for_board)."""
        board_id = self.session_boards.get(session_id)
        if board_id is None:
            return
        now = timezone.now()
        for stretch in self.stretches.get(session_id, []):
            if stretch[2] is None:
                stretch[2] = now
        connection = self.boards.get(board_id)
        if connection is not None and connection.session_id == session_id:
            self.set_streaming(board_id, False)
            await self.set_status(board_id, Board.Status.ONLINE)
        if not self.stretches.get(session_id):
            self.finish_session(session_id)
            return
        self.ending.add(session_id)
        self.keep_for_board(session_id, now, lambda: session_id in self.ending and self.finish_session(session_id))

    def finish_session(self, session_id: uuid.UUID):
        """Forgets an ended session: its stretches, and the link to its board."""
        self.ending.discard(session_id)
        self.stretches.pop(session_id, None)
        board_id = self.session_boards.pop(session_id, None)
        connection = self.boards.get(board_id)
        if connection is not None and connection.session_id == session_id:
            connection.session_id = None
        logger.info("Session %s done with board %s", session_id, board_id)

    def start_recording(self, session_id: uuid.UUID, talk_id: uuid.UUID, at: datetime):
        """A talk started or resumed at `at`: samples from then on are stored."""
        stretches = self.stretches.get(session_id)
        if stretches is None or session_id in self.ending:
            return
        self.close_stretches(session_id, None, at)
        stretches.append([talk_id, at, None])

    def pause_recording(self, session_id: uuid.UUID, at: datetime):
        """The open talk paused at `at`: samples from then on aren't stored."""
        self.close_stretches(session_id, None, at)

    def stop_recording(self, talk_id: uuid.UUID, at: datetime):
        """A talk ended (finished or discarded) at `at`: no more samples for it."""
        for session_id in list(self.stretches):
            self.close_stretches(session_id, talk_id, at)

    def close_stretches(self, session_id: uuid.UUID, talk_id: uuid.UUID | None, at: datetime):
        """Closes the session's open stretch (only the talk's, if talk_id is
        given) at `at`. It waits for the board's next BATCH to store its last
        samples, and is forgotten after CLOSING_SECONDS if none comes (longer
        while the board is away, see keep_for_board)."""
        stretches = self.stretches.get(session_id, [])
        for stretch in stretches:
            if stretch[2] is None and talk_id in (None, stretch[0]):
                stretch[2] = at
                self.keep_for_board(
                    session_id, at, lambda stretch=stretch: stretch in stretches and stretches.remove(stretch))

    def keep_for_board(self, session_id: uuid.UUID, since: datetime, forget):
        """Calls forget() once the session's board can't send anything more
        for it: CLOSING_SECONDS from now if the board is connected, but while
        it is away, and for CLOSING_SECONDS after it is back (time for the
        samples it sends again), checked again every CLOSING_SECONDS, up to
        OFFLINE_KEEP_SECONDS after `since` (by then the board has lost them)."""
        def check():
            connection = self.boards.get(self.session_boards.get(session_id))
            back_recently = (connection is not None
                             and timezone.now() - connection.connected_at < timedelta(seconds=CLOSING_SECONDS))
            if ((connection is None or back_recently)
                    and timezone.now() - since < timedelta(seconds=OFFLINE_KEEP_SECONDS)):
                asyncio.get_running_loop().call_later(CLOSING_SECONDS, check)
                return
            forget()

        asyncio.get_running_loop().call_later(CLOSING_SECONDS, check)

    def board_connected(self, session_id: uuid.UUID) -> bool | None:
        """Whether the session's board is connected now; None when the session
        has no board here (none chosen, or not live in this process)."""
        board_id = self.session_boards.get(session_id)
        if board_id is None:
            return None
        return board_id in self.boards

    async def set_status(self, board_id: int, status: str):
        """Saves the board's status (Board.Status), only if it changed."""
        await Board.objects.filter(id=board_id).exclude(status=status).aupdate(status=status)

    def set_streaming(self, board_id: int, on: bool, mode: Mode = Mode.PASSIVE,
                      difficulty: int = 0) -> bool:
        """Turns a connected board's streaming on or off by sending STATE
        again (same live key). On: the board sends BATCH over TCP and LIVE over
        UDP; off: it stops. mode and difficulty (1-5, 0 = none) only matter
        while on. False if the board isn't connected."""
        connection = self.boards.get(board_id)
        if connection is None:
            return False
        connection.streaming = on
        connection.send(protocol.encode_frame(FrameType.STATE, protocol.STATE.pack(
            int(on), BATCH_INTERVAL_MS, SAMPLE_RATE_HZ, mode, difficulty,
            connection.live_key)))
        # Every STATE sent, with what it carries (difficulty included, in both modes).
        logger.info("%s STATE sent: streaming %s, %s, difficulty %d", connection, "on" if on else "off",
                    mode.name.lower(), difficulty)
        return True

    def board_settings(self, board_id: int) -> tuple[Mode, int]:
        """The mode and difficulty the board is in: what it last said in a
        sample, or what was last sent to it; passive and 1 before either."""
        return self.state.get(board_id, (Mode.PASSIVE, 1))

    def set_settings(self, board_id: int, mode: Mode, difficulty: int) -> bool:
        """The trainer changed the board's mode or difficulty (1 to 5, between
        talks): kept, and sent to the board right away as a new STATE that
        leaves streaming as it is. False when the board isn't connected: it
        gets them in STATE when it connects."""
        self.state[board_id] = (mode, difficulty)
        connection = self.boards.get(board_id)
        if connection is None:
            logger.info("Board %s settings %s, difficulty %d kept: it isn't connected, it gets them when it "
                        "connects", board_id, mode.name.lower(), difficulty)
            return False
        return self.set_streaming(board_id, connection.streaming, mode, difficulty)

    def learn_state(self, board_id: int, sample: protocol.Sample):
        """The board's own word for what it is in: a sample while it is passive
        or active says which, and its difficulty (0 = none says nothing)."""
        if sample.op_state in (OpState.PASSIVE, OpState.ACTIVE):
            mode = Mode.ACTIVE if sample.op_state == OpState.ACTIVE else Mode.PASSIVE
            difficulty = sample.difficulty or self.board_settings(board_id)[1]
            self.state[board_id] = (mode, difficulty)

    async def send_command(self, board_id: int, command: Command) -> dict:
        """Asks a connected board to do `command` (CALIBRATE or CLEAR_FAULT)
        and waits up to COMMAND_TIMEOUT_SECONDS for its CMD_RESULT. Returns
        {"command": "calibrate", "accepted": True}: for a calibration that
        only means it has begun; calibrated_at is saved when it ends well.

        Raises ValidationError, with the code: board_offline (not connected,
        or it disconnected while waiting), board_in_session (it streams for a
        live session, or one that just ended and waits for its last BATCH:
        nothing is sent), command_timeout (no answer), or the board's own
        refusal, as its Reason (invalid_state, busy, failed, ...)."""
        connection = self.boards.get(board_id)
        if connection is None:
            raise ValidationError("The board isn't connected.", code=BOARD_NOT_CONNECTED)
        if connection.streaming or connection.session_id in self.ending:
            raise ValidationError("The board is in a live session. Wait until the session has ended.",
                                  code=BOARD_IN_SESSION)
        self.next_cmd_id = (self.next_cmd_id + 1) & 0xFFFFFFFF
        key = (board_id, self.next_cmd_id)
        self.pending[key] = asyncio.get_running_loop().create_future()
        connection.send(protocol.encode_frame(FrameType.CMD, protocol.CMD.pack(self.next_cmd_id, command)))
        try:
            ok, reason = await asyncio.wait_for(self.pending[key], COMMAND_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            raise ValidationError("The board didn't answer in time.", code=COMMAND_TIMEOUT) from None
        except ConnectionError:
            raise ValidationError("The board disconnected.", code=BOARD_NOT_CONNECTED) from None
        finally:
            self.pending.pop(key, None)
        if not ok:
            refusal = Reason(reason).name.lower()
            raise ValidationError(f"The board refused: {refusal.replace('_', ' ')}.", code=refusal)
        return {"command": command.name.lower(), "accepted": True}

    async def keep_alive(self, connection: BoardConnection):
        """PING every PING_SECONDS (the board drops a silent server after
        15 s), and every STATUS_EVERY-th time a STATUS_REQ too."""
        poll_id = 0
        while True:
            await asyncio.sleep(PING_SECONDS)
            connection.send(protocol.encode_frame(FrameType.PING, protocol.PING.pack(time.time_ns() // 1000)))
            poll_id += 1
            if poll_id % STATUS_EVERY == 0:
                connection.send(protocol.encode_frame(FrameType.STATUS_REQ, protocol.STATUS_REQ.pack(poll_id)))

    # --- UDP ---

    def handle_live(self, data: bytes, address):
        """One UDP LIVE packet. Dropped quietly unless it is from a connected
        board, with its boot_id, checks out and is newer than the last one."""
        try:
            packet_type, _, device_id, boot_id = protocol.read_packet_header(data)
            connection = self.boards.get(device_id)
            if (packet_type != PacketType.LIVE or connection is None or boot_id != connection.boot_id
                    or not connection.streaming):
                return
            if self.allow_insecure:
                samples = protocol.decode_signed(connection.token, data)
                newest = samples[-1].seq if samples else -1
            else:
                newest, samples = protocol.decode_encrypted(connection.aesgcm, data)
        except (ProtocolError, struct.error) as error:
            logger.debug("LIVE packet from %s dropped: %s", address[0], error)
            return
        if not samples or newest <= connection.last_live:
            return
        connection.last_live = newest
        self.learn_state(connection.board_id, samples[-1])

        # The newest sample to the session's screen; the rest of the packet's
        # are only shown in the log (the complete record comes through BATCH).
        if (self.on_live is not None and connection.session_id is not None
                and self.on_live(connection.session_id, samples[-1])):
            connection.live_sent += 1
        connection.live_packets += 1
        now = time.monotonic()
        if now - connection.live_logged_at >= 1:
            sample = samples[-1]
            logger.info("%s LIVE: %d packets/s (%d sent to the screen), seq %d, CoP %+.1f / %+.1f mm, "
                        "roll %+.2f, pitch %+.2f, disturbance %+.1f / %+.1f mm, %s%s",
                        connection, connection.live_packets, connection.live_sent,
                        sample.seq, sample.cop_x, sample.cop_y, sample.roll, sample.pitch,
                        sample.dist_x, sample.dist_y, OpState(sample.op_state).name,
                        f", {sample.flags!r}" if sample.flags else "")
            connection.live_packets = 0
            connection.live_sent = 0
            connection.live_logged_at = now
