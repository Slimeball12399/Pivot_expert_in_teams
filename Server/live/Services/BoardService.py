"""The board gateway: the boards' TCP and UDP connections, kept in memory only.

TCP (one connection per board, open while the board is on):
  NONCE -> HELLO (checked with the board's token) -> STATE, then PING and
  STATUS_REQ to keep it open, BATCH frames in and ACKs out, events in.
UDP (one socket for every board): LIVE packets, accepted only from a board
  that is connected over TCP, with its boot_id, signed (bench) or encrypted
  with the live key from STATE (secure), and newer than the last one.

For now nothing is stored and there are no sessions yet: a board connects
with streaming off (STATE after HELLO), and set_streaming() turns it on and
off; everything is only written to the log (BATCH ACKed right away, LIVE
once a second per board). See
live/board_comms/BoardComms.md for the design and what comes next.

The gateway itself only speaks plain TCP: TLS is done by NGINX in front of
it (on the VPS), which passes the connection on. Secure or bench is one
switch for the whole server, BOARD_ALLOW_INSECURE: off, only secure boards
may connect (through NGINX's TLS); on, only bench boards (plain TCP, for
local testing). One instance per live process (live/runtime.py), started and
stopped by pivot/live_asgi.py.
"""

import asyncio
import logging
import os
import struct
import time

from django.utils import timezone

from core.models import Board
from live.board_comms import protocol
from live.board_comms.commands import Event, Mode, OpState, Reason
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
# What STATE asks for while there are no sessions yet.
BATCH_INTERVAL_MS = 2000
SAMPLE_RATE_HZ = 100


class BoardService:
    def __init__(self, tcp_port: int, udp_port: int, allow_insecure: bool):
        self.tcp_port = tcp_port
        self.udp_port = udp_port
        self.allow_insecure = allow_insecure
        # The connected boards, by number. The UDP side only accepts packets
        # from boards in here.
        self.boards: dict[int, BoardConnection] = {}
        self.tcp_server: asyncio.Server | None = None
        self.udp_transport: asyncio.DatagramTransport | None = None

    # --- Start and stop ---

    async def start(self):
        """Opens the TCP server and the UDP socket, on every interface."""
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
        """Closes every board's connection, then the TCP server and the UDP socket."""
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
            await Board.objects.filter(id=board_id).aupdate(firmware_version=firmware, last_online_at=now)

            # Connected, not streaming yet: set_streaming() turns it on.
            connection.send(protocol.encode_frame(FrameType.STATE, protocol.STATE.pack(
                0, BATCH_INTERVAL_MS, SAMPLE_RATE_HZ, Mode.PASSIVE, 0, live_key)))
            await writer.drain()
            connection.keep_alive = asyncio.create_task(self.keep_alive(connection))
            logger.info("%s connected from %s, firmware %#06x, %s; STATE sent (not streaming)",
                        connection, address[0], firmware, ", ".join(flag.name for flag in HelloFlag if flag in flags) or "no flags")

            while True:
                frame_type, payload = await asyncio.wait_for(protocol.read_frame(reader), SILENT_SECONDS)
                self.handle_frame(connection, frame_type, payload)
                await writer.drain()
        except (ValueError, struct.error, asyncio.IncompleteReadError, asyncio.TimeoutError,
                ConnectionError, OSError) as error:
            # ValueError: ProtocolError, or a number outside the protocol's enums.
            logger.info("Board connection from %s closed: %s", address[0] if address else "?",
                        str(error) or type(error).__name__)
        except Exception:
            logger.exception("Board connection from %s failed", address[0] if address else "?")
        finally:
            writer.close()
            if connection is not None:
                connection.close()
                # Only if it is still the current one (not replaced by a newer connection).
                if self.boards.get(connection.board_id) is connection:
                    del self.boards[connection.board_id]
                    await Board.objects.filter(id=connection.board_id).aupdate(
                        last_online_at=timezone.now())
                logger.info("%s disconnected", connection)

    def handle_frame(self, connection: BoardConnection, frame_type: int, payload: bytes):
        """One frame from a registered board."""
        if frame_type == FrameType.BATCH:
            packet_type, _, device_id, boot_id = protocol.read_packet_header(payload)
            if packet_type != PacketType.BATCH or (device_id, boot_id) != (connection.board_id, connection.boot_id):
                raise ProtocolError("BATCH for another board or boot.")
            samples = protocol.decode_signed(connection.token, payload)
            if samples:
                logger.info("%s BATCH: %d samples, seq %d to %d", connection,
                            len(samples), samples[0].seq, samples[-1].seq)
                # To do: store the samples first; ACK means "stored", the board then frees them.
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
        elif frame_type == FrameType.EVENT:
            t_us, seq, event = protocol.EVENT.unpack_from(payload)
            args = payload[protocol.EVENT.size:]
            if event == Event.STATE_CHANGED:
                old, new = protocol.EVENT_STATE_CHANGED.unpack(args)
                logger.info("%s state %s -> %s", connection, OpState(old).name, OpState(new).name)
            elif event == Event.CMD_RESULT:
                cmd_id, ok, reason = protocol.EVENT_CMD_RESULT.unpack(args)
                logger.info("%s command %d: %s", connection, cmd_id, "ok" if ok else Reason(reason).name)
            elif event == Event.CALIBRATION_RESULT:
                ok, reason, roll, pitch = protocol.EVENT_CALIBRATION_RESULT.unpack(args)
                logger.info("%s calibration %s, roll offset %+.2f, pitch offset %+.2f", connection,
                            "done" if ok else f"failed ({Reason(reason).name})", roll / 100, pitch / 100)
            elif event == Event.FAULT:
                (code,) = protocol.EVENT_FAULT.unpack(args)
                logger.warning("%s FAULT %d", connection, code)
            else:
                logger.info("%s unknown event %d", connection, event)
        else:
            logger.info("%s unexpected frame type %s", connection, frame_type)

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
            int(on), BATCH_INTERVAL_MS, SAMPLE_RATE_HZ, mode, difficulty, connection.live_key)))
        logger.info("%s streaming %s%s", connection, "on" if on else "off",
                    f", {mode.name.lower()}, difficulty {difficulty}" if on else "")
        return True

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

        # To do: send the samples to the board's session (data channels).
        connection.live_packets += 1
        now = time.monotonic()
        if now - connection.live_logged_at >= 1:
            sample = samples[-1]
            logger.info("%s LIVE: %d packets/s, seq %d, CoP %+.1f / %+.1f mm, roll %+.2f, pitch %+.2f, "
                        "disturbance %+.1f / %+.1f mm, %s%s", connection, connection.live_packets,
                        sample.seq, sample.cop_x, sample.cop_y, sample.roll, sample.pitch,
                        sample.dist_x, sample.dist_y, OpState(sample.op_state).name,
                        f", {sample.flags!r}" if sample.flags else "")
            connection.live_packets = 0
            connection.live_logged_at = now
