"""The board protocol, wire format v2: how frames (TCP) and sample packets
(TCP BATCH, UDP LIVE) are laid out in bytes, and how they are signed and
encrypted. Agreed with the embedded team; their simulator (pivot-board-sim)
speaks exactly this. What the rest of `live` talks about (Command, Event,
OpState, Mode, Reason) is in live/board_comms/commands.py; the flow is in live/board_comms/BoardComms.md.

Everything is little-endian and packed, numbers are integers on the wire:
positions in 0.1 mm, angles in 0.01 degree, times in microseconds.

TCP frame:  length u32 | type u8 | payload            (length = 1 + payload)

Sample packet: header | samples | signature
  header    version u8 | type u8 | count u16 | device_id u32 | boot_id u32
  sample    28 B each, SAMPLE below
  signed    (every BATCH, LIVE in bench mode):
            header | samples | first 8 B of HMAC-SHA256(token, header + samples)
  encrypted (LIVE in secure mode):
            header | counter u32 | AES-256-GCM(samples) | 16 B GCM tag
            key: the live key from STATE; nonce: device_id | boot_id | counter
            (3 x u32); header + counter are readable but authenticated

The token is used as its text (token.encode()), the same as the board.
"""

import hashlib
import hmac
import struct
from dataclasses import dataclass
from enum import IntEnum, IntFlag

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

VERSION = 2
NONCE_LENGTH = 16
HMAC_LENGTH = 32  # full HMAC-SHA256, in HELLO
HMAC_TAG_LENGTH = 8  # shortened HMAC-SHA256, on signed packets
GCM_TAG_LENGTH = 16
LIVE_KEY_LENGTH = 32  # AES-256
# The biggest frame the server reads: a BATCH of 500 samples is about 14 KB.
MAX_FRAME_LENGTH = 64 * 1024
# The board drops any frame from the server bigger than this.
MAX_SERVER_FRAME_LENGTH = 600


class FrameType(IntEnum):
    """The first byte of every TCP frame, after its length."""
    NONCE = 1  # server -> board: 16 random bytes to sign
    HELLO = 2  # board -> server: who it is, signed with its token
    STATE = 3  # server -> board: stream on/off, batch interval, rate, mode, difficulty, live key
    BATCH = 4  # board -> server: a signed sample packet of buffered samples
    ACK = 5  # server -> board: samples up to here are stored
    PING = 6  # server -> board: keep-alive; the first one sets the board's clock
    PONG = 7  # board -> server: answer to PING
    CMD = 8  # server -> board: a Command (live/board_comms/commands.py)
    EVENT = 9  # board -> server: an Event (live/board_comms/commands.py)
    STATUS_REQ = 10  # server -> board: alive poll
    STATUS = 11  # board -> server: answer to STATUS_REQ


class PacketType(IntEnum):
    """type in a sample packet's header."""
    LIVE = 1  # UDP, for the live display; never ACKed
    BATCH = 2  # inside a TCP BATCH frame; ACKed once stored


class HelloFlag(IntFlag):
    """flags in HELLO."""
    WIFI_POWERSAVE = 1 << 0
    BENCH = 1 << 1  # bench build: plain TCP, signed LIVE (needs BOARD_ALLOW_INSECURE)


class SampleFlag(IntFlag):
    """flags in every sample."""
    SENSOR_FAULT = 1 << 0
    CELL_SATURATED = 1 << 1
    CLOCK_UNSYNCED = 1 << 2  # no PING yet since the board started
    QUEUE_DROPPED = 1 << 3  # the board's buffer overflowed: samples before this one are missing
    DISTURBANCE = 1 << 4
    CALIBRATING = 1 << 5


# --- Byte layouts ---

FRAME_LENGTH = struct.Struct("<I")
PACKET_HEADER = struct.Struct("<BBHII")  # version, type, count, device_id, boot_id
LIVE_COUNTER = struct.Struct("<I")
# t_us u64 (board clock, us since the Unix epoch), seq u32 (+1 per sample in a
# boot), cop_x, cop_y i16 (0.1 mm from the board centre, x right, y front,
# before the disturbance), roll, pitch i16 (0.01 degree), dist_x, dist_y i16
# (0.1 mm, 0 when passive), op_state u8, difficulty u8 (0 = none), flags u16
SAMPLE = struct.Struct("<QIhhhhhhBBH")
# HELLO: device_id u32, boot_id u32, firmware u16, flags u8, then
# HMAC-SHA256(token, nonce + these 11 bytes)
HELLO = struct.Struct("<IIHB")
# STATE: stream_on u8, batch_interval_ms u16, sample_rate_hz u16, mode u8,
# difficulty u8, live_key 32 B (zeros in bench mode)
STATE = struct.Struct("<BHHBB32s")
ACK = struct.Struct("<II")  # boot_id, last stored seq
PING = struct.Struct("<Q")  # t1: server time, us
PONG = struct.Struct("<QQQ")  # t1, t2 (board received), t3 (board sent)
CMD = struct.Struct("<IB")  # cmd_id, Command, then the command's arguments
EVENT = struct.Struct("<QIB")  # t_us, seq at the time, Event, then its arguments
EVENT_STATE_CHANGED = struct.Struct("<BB")  # from OpState, to OpState
EVENT_CMD_RESULT = struct.Struct("<IBB")  # cmd_id, ok, Reason
EVENT_CALIBRATION_RESULT = struct.Struct("<BBhh")  # ok, Reason, roll and pitch offset (0.01 degree)
EVENT_FAULT = struct.Struct("<H")  # fault code
STATUS_REQ = struct.Struct("<I")  # poll_id
# STATUS: poll_id u32, op_state u8, fault u16, uptime_s u32, rssi_dbm i8,
# stream_on u8, unacked u16, last_acked_seq u32, free_heap_kb u16, firmware u16
STATUS = struct.Struct("<IBHIbBHIHH")


class ProtocolError(ValueError):
    """A frame or packet that doesn't follow the protocol, or whose
    signature is wrong. The connection is closed, the packet dropped."""


@dataclass(slots=True)
class Sample:
    """One sample, in mm and degrees."""
    t_us: int
    seq: int
    cop_x: float
    cop_y: float
    roll: float
    pitch: float
    dist_x: float
    dist_y: float
    op_state: int
    difficulty: int
    flags: SampleFlag

    @classmethod
    def unpack_from(cls, buffer, offset: int = 0) -> "Sample":
        t_us, seq, cop_x, cop_y, roll, pitch, dist_x, dist_y, op_state, difficulty, flags = \
            SAMPLE.unpack_from(buffer, offset)
        return cls(t_us, seq, cop_x / 10, cop_y / 10, roll / 100, pitch / 100,
                   dist_x / 10, dist_y / 10, op_state, difficulty, SampleFlag(flags))


# --- TCP frames ---

def encode_frame(frame_type: FrameType, payload: bytes = b"") -> bytes:
    """A whole frame as sent: length, type, payload."""
    return FRAME_LENGTH.pack(1 + len(payload)) + bytes([frame_type]) + payload


async def read_frame(reader) -> tuple[int, bytes]:
    """The next frame from an asyncio StreamReader: (type, payload). The type
    is a FrameType, or the plain number if it is one we don't know. Raises
    asyncio.IncompleteReadError when the connection closes."""
    (length,) = FRAME_LENGTH.unpack(await reader.readexactly(FRAME_LENGTH.size))
    if not 1 <= length <= MAX_FRAME_LENGTH:
        raise ProtocolError(f"Frame length {length} out of range.")
    data = await reader.readexactly(length)
    try:
        return FrameType(data[0]), data[1:]
    except ValueError:
        return data[0], data[1:]


def check_hello(token: str, nonce: bytes, payload: bytes) -> tuple[int, int, int, HelloFlag]:
    """Checks a HELLO against the nonce we sent and the board's token, and
    returns (device_id, boot_id, firmware, flags). Look the board up by
    read_hello_id first to get its token."""
    if len(payload) != HELLO.size + HMAC_LENGTH:
        raise ProtocolError("HELLO has the wrong length.")
    fields, signature = payload[:HELLO.size], payload[HELLO.size:]
    expected = hmac.new(token.encode(), nonce + fields, hashlib.sha256).digest()
    if not hmac.compare_digest(expected, signature):
        raise ProtocolError("HELLO signature is wrong.")
    device_id, boot_id, firmware, flags = HELLO.unpack(fields)
    return device_id, boot_id, firmware, HelloFlag(flags)


def read_hello_id(payload: bytes) -> int:
    """The device_id a HELLO claims, before it is checked: to find the board
    and its token."""
    if len(payload) != HELLO.size + HMAC_LENGTH:
        raise ProtocolError("HELLO has the wrong length.")
    return HELLO.unpack_from(payload)[0]


# --- Sample packets ---

def read_packet_header(data: bytes) -> tuple[int, int, int, int]:
    """(type, count, device_id, boot_id) of a sample packet, before it is
    checked: to find the board it claims to come from."""
    if len(data) < PACKET_HEADER.size:
        raise ProtocolError("Packet shorter than its header.")
    version, packet_type, count, device_id, boot_id = PACKET_HEADER.unpack_from(data)
    if version != VERSION:
        raise ProtocolError(f"Packet version {version}, expected {VERSION}.")
    return packet_type, count, device_id, boot_id


def decode_signed(token: str, data: bytes) -> list[Sample]:
    """The samples of a signed packet (every BATCH, LIVE in bench mode),
    after checking its length and its HMAC tag with the board's token."""
    _, count, _, _ = read_packet_header(data)
    if len(data) != PACKET_HEADER.size + count * SAMPLE.size + HMAC_TAG_LENGTH:
        raise ProtocolError("Signed packet has the wrong length.")
    body, tag = data[:-HMAC_TAG_LENGTH], data[-HMAC_TAG_LENGTH:]
    expected = hmac.new(token.encode(), body, hashlib.sha256).digest()[:HMAC_TAG_LENGTH]
    if not hmac.compare_digest(expected, tag):
        raise ProtocolError("Packet signature is wrong.")
    return [Sample.unpack_from(data, PACKET_HEADER.size + i * SAMPLE.size) for i in range(count)]


def decode_encrypted(aesgcm: AESGCM, data: bytes) -> tuple[int, list[Sample]]:
    """(counter, samples) of an encrypted LIVE packet (secure mode), after
    decrypting it with the live key. A wrong key, a changed byte or a changed
    header all fail the GCM check."""
    _, count, device_id, boot_id = read_packet_header(data)
    head_length = PACKET_HEADER.size + LIVE_COUNTER.size
    if len(data) != head_length + count * SAMPLE.size + GCM_TAG_LENGTH:
        raise ProtocolError("Encrypted packet has the wrong length.")
    (counter,) = LIVE_COUNTER.unpack_from(data, PACKET_HEADER.size)
    nonce = struct.pack("<III", device_id, boot_id, counter)
    try:
        plain = aesgcm.decrypt(nonce, data[head_length:], data[:head_length])
    except Exception as error:  # cryptography's InvalidTag
        raise ProtocolError("Packet doesn't decrypt with the live key.") from error
    return counter, [Sample.unpack_from(plain, i * SAMPLE.size) for i in range(count)]
