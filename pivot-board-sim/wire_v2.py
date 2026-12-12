"""Board <-> server wire format v2 (proposal), as spoken by the simulator.

This is the simulator's own copy of the protocol. The server (`realtime`) and
`protocol/telemetry.py` still speak v1 until they are updated to match.

What changed from v1:
  * A sample is 28 B and carries what the app needs, not raw cells:
    centre of pressure (CoP) x/y, roll/pitch, and the disturbance vector x/y.
  * STATE carries the per-connection settings: stream_on, batch interval,
    sample rate, mode (passive/active), difficulty (1-5) and the 32-byte live key.
  * Calibration is a CMD; the board answers CMD_RESULT, then CALIBRATION_RESULT.
  * STATUS_REQ / STATUS (alive poll) are part of the protocol.
  * Secure mode: TCP inside TLS, UDP LIVE encrypted with AES-256-GCM using the
    live key. Bench mode: plain TCP, UDP LIVE signed with HMAC (as in v1).

Everything is little-endian and packed. Units on the wire are integers:
mm x 10 for positions, degrees x 100 for angles.
"""

from __future__ import annotations

import hashlib
import hmac
import struct
from dataclasses import dataclass

VERSION = 2

MSG_LIVE = 1
MSG_BATCH = 2

# Header: version u8 | msg_type u8 | count u16 | device_id u32 | boot_id u32
HEADER = struct.Struct("<BBHII")

# Sample, 28 B:
#   t_us u64        board clock, microseconds since Unix epoch
#   seq u32         +1 per sample within a boot (100 Hz)
#   cop_x, cop_y    i16, 0.1 mm, centre of pressure from the board centre
#                   (x = right, y = front), measured BEFORE disturbance offsets
#   roll, pitch     i16, 0.01 degree
#   dist_x, dist_y  i16, 0.1 mm, disturbance vector (0 when passive)
#   op_state u8     OpState below
#   difficulty u8   1-5 (0 = none set)
#   flags u16       FLAG_* below
SAMPLE = struct.Struct("<QIhhhhhhBBH")
assert HEADER.size == 12 and SAMPLE.size == 28

HMAC_TAG_LEN = 8      # bench LIVE and BATCH: first 8 B of HMAC-SHA256(token, ...)
GCM_TAG_LEN = 16      # secure LIVE
LIVE_COUNTER = struct.Struct("<I")

FLAG_SENSOR_FAULT = 1 << 0
FLAG_CELL_SATURATED = 1 << 1
FLAG_CLOCK_UNSYNCED = 1 << 2
FLAG_QUEUE_DROPPED = 1 << 3
FLAG_DISTURBANCE = 1 << 4
FLAG_CALIBRATING = 1 << 5

# OpState
OP_BOOT, OP_SELF_TEST, OP_IDLE, OP_CALIBRATING, OP_READY, OP_PASSIVE, OP_ACTIVE, \
    OP_PAUSED, OP_FAULT, OP_MAINTENANCE, OP_OTA = range(11)
OP_NAMES = ["BOOT", "SELF_TEST", "IDLE", "CALIBRATING", "READY", "PASSIVE", "ACTIVE",
            "PAUSED", "FAULT", "MAINTENANCE", "OTA_UPDATING"]

MODE_PASSIVE, MODE_ACTIVE = 0, 1

# Difficulty -> max offset per load cell, as a fraction of body weight.
DIFFICULTY_MAX_BW = {1: 0.05, 2: 0.10, 3: 0.15, 4: 0.20, 5: 0.25}

# Half the distance between left/right (and front/back) cells, mm. Placeholder
# until mechatronics gives the real geometry; must match the server.
HALF_SPAN_MM = 200.0

# --------------------------------------------------------------------- TCP

FRAME_LEN = struct.Struct("<I")
MAX_RX_SERVER_FRAME = 600            # the board drops anything bigger from the server

F_NONCE, F_HELLO, F_STATE, F_BATCH, F_ACK, F_PING, F_PONG, F_CMD, F_EVENT, \
    F_STATUS_REQ, F_STATUS = range(1, 12)
FRAME_NAMES = {F_NONCE: "NONCE", F_HELLO: "HELLO", F_STATE: "STATE", F_BATCH: "BATCH",
               F_ACK: "ACK", F_PING: "PING", F_PONG: "PONG", F_CMD: "CMD", F_EVENT: "EVENT",
               F_STATUS_REQ: "STATUS_REQ", F_STATUS: "STATUS"}

NONCE_LEN = 16
HELLO_FIELDS = struct.Struct("<IIHB")          # device_id, boot_id, fw, flags (+ 32 B HMAC)
HELLO_FLAG_WIFI_POWERSAVE = 1 << 0
HELLO_FLAG_BENCH = 1 << 1                       # board runs the bench build (no TLS)

# STATE, 39 B: stream_on u8, batch_interval_ms u16, sample_rate_hz u16,
#              mode u8, difficulty u8, live_key[32]
STATE = struct.Struct("<BHHBB32s")
ACK = struct.Struct("<II")                      # boot_id, last stored seq
PING = struct.Struct("<Q")                      # t1
PONG = struct.Struct("<QQQ")                    # t1, t2, t3

# CMD: cmd_id u32, cmd u8, args
CMD_HEAD = struct.Struct("<IB")
CMD_CALIBRATE = 2
CMD_CLEAR_FAULT = 7
CMD_NAMES = {CMD_CALIBRATE: "CALIBRATE", CMD_CLEAR_FAULT: "CLEAR_FAULT"}

# EVENT: t_us u64, seq_at u32, event u8, args
EVENT_HEAD = struct.Struct("<QIB")
EV_STATE_CHANGED = 1          # from u8, to u8
EV_CMD_RESULT = 2             # cmd_id u32, ok u8, reason u8
EV_CALIBRATION_RESULT = 3     # ok u8, reason u8, roll_offset i16, pitch_offset i16 (0.01 deg)
EV_FAULT = 4                  # code u16
EV_STATE_CHANGED_ARGS = struct.Struct("<BB")
EV_CMD_RESULT_ARGS = struct.Struct("<IBB")
EV_CALIBRATION_RESULT_ARGS = struct.Struct("<BBhh")
EV_FAULT_ARGS = struct.Struct("<H")

R_OK, R_INVALID_STATE, R_BAD_ARGS, R_UNKNOWN_CMD, R_BUSY, R_NOT_IMPLEMENTED, R_FAILED = range(7)

STATUS_REQ = struct.Struct("<I")                # poll_id
# STATUS: poll_id u32, op_state u8, fault u16, uptime_s u32, rssi_dbm i8,
#         stream_on u8, unacked u16, last_acked_seq u32, free_heap_kb u16, fw u16
STATUS = struct.Struct("<IBHIbBHIHH")


class ProtocolError(ValueError):
    pass


def frame(ftype: int, payload: bytes = b"") -> bytes:
    return FRAME_LEN.pack(1 + len(payload)) + bytes([ftype]) + payload


async def read_frame(reader, max_len: int = 64 * 1024) -> tuple[int, bytes]:
    (length,) = FRAME_LEN.unpack(await reader.readexactly(FRAME_LEN.size))
    if not 1 <= length <= max_len:
        raise ProtocolError(f"bad frame length {length}")
    data = await reader.readexactly(length)
    return data[0], data[1:]


def hello_payload(token: bytes, nonce: bytes, device_id: int, boot_id: int, fw: int, flags: int) -> bytes:
    fields = HELLO_FIELDS.pack(device_id, boot_id, fw, flags)
    return fields + hmac.new(token, nonce + fields, hashlib.sha256).digest()


def event(t_us: int, seq_at: int, code: int, args: bytes = b"") -> bytes:
    return frame(F_EVENT, EVENT_HEAD.pack(t_us, seq_at, code) + args)


# --------------------------------------------------------------------- samples

@dataclass(slots=True)
class Sample:
    t_us: int
    seq: int
    cop_x: float          # mm
    cop_y: float          # mm
    roll: float           # deg
    pitch: float          # deg
    dist_x: float         # mm
    dist_y: float         # mm
    op_state: int
    difficulty: int
    flags: int

    def pack(self) -> bytes:
        return SAMPLE.pack(self.t_us, self.seq & 0xFFFFFFFF,
                           _i16(self.cop_x * 10), _i16(self.cop_y * 10),
                           _i16(self.roll * 100), _i16(self.pitch * 100),
                           _i16(self.dist_x * 10), _i16(self.dist_y * 10),
                           self.op_state, self.difficulty, self.flags)

    @classmethod
    def unpack_from(cls, buf, offset: int = 0) -> "Sample":
        t, seq, cx, cy, r, p, dx, dy, op, diff, fl = SAMPLE.unpack_from(buf, offset)
        return cls(t, seq, cx / 10, cy / 10, r / 100, p / 100, dx / 10, dy / 10, op, diff, fl)


def _i16(v: float) -> int:
    return max(-32768, min(32767, round(v)))


def centre_of_pressure(fl: float, fr: float, bl: float, br: float) -> tuple[float, float]:
    """CoP in mm from the board centre, from the 4 cells (FL, FR, BL, BR)."""
    total = fl + fr + bl + br
    if total <= 1e-6:
        return 0.0, 0.0
    return (HALF_SPAN_MM * ((fr + br) - (fl + bl)) / total,
            HALF_SPAN_MM * ((fl + fr) - (bl + br)) / total)


def disturbance_vector(o_fl: float, o_fr: float, o_bl: float, o_br: float) -> tuple[float, float]:
    """Disturbance vector in mm from the board centre.

    The offsets are fractions of body weight added to each cell. The vector is
    how far those offsets alone move the CoP, relative to the body weight:
        x = L * ((oFR + oBR) - (oFL + oBL))
        y = L * ((oFL + oFR) - (oBL + oBR))
    It does not depend on the person's weight, because the offsets are in %BW.
    """
    L = HALF_SPAN_MM
    return L * ((o_fr + o_br) - (o_fl + o_bl)), L * ((o_fl + o_fr) - (o_bl + o_br))


# --------------------------------------------------------------------- messages

def encode_bench(token: bytes, msg_type: int, device_id: int, boot_id: int, packed: list[bytes]) -> bytes:
    """header | samples | HMAC tag (8 B). Used for every BATCH, and for LIVE in bench mode."""
    body = HEADER.pack(VERSION, msg_type, len(packed), device_id, boot_id) + b"".join(packed)
    return body + hmac.new(token, body, hashlib.sha256).digest()[:HMAC_TAG_LEN]


def gcm_nonce(device_id: int, boot_id: int, counter: int) -> bytes:
    return struct.pack("<III", device_id, boot_id, counter)


def encode_live_secure(aesgcm, device_id: int, boot_id: int, counter: int, packed: list[bytes]) -> bytes:
    """header (12 B) | counter u32 | AES-GCM(samples) | GCM tag (16 B).
    header + counter are associated data: readable, but authenticated."""
    head = HEADER.pack(VERSION, MSG_LIVE, len(packed), device_id, boot_id) + LIVE_COUNTER.pack(counter)
    return head + aesgcm.encrypt(gcm_nonce(device_id, boot_id, counter), b"".join(packed), head)


def decode_message(token: bytes, data: bytes) -> tuple[tuple, list[Sample]]:
    """Inverse of encode_bench (for tests and the server side)."""
    h = HEADER.unpack_from(data, 0)
    if h[0] != VERSION or len(data) != HEADER.size + SAMPLE.size * h[2] + HMAC_TAG_LEN:
        raise ProtocolError("bad length/version")
    body, tag = data[:-HMAC_TAG_LEN], data[-HMAC_TAG_LEN:]
    if not hmac.compare_digest(hmac.new(token, body, hashlib.sha256).digest()[:HMAC_TAG_LEN], tag):
        raise ProtocolError("bad tag")
    return h, [Sample.unpack_from(data, HEADER.size + i * SAMPLE.size) for i in range(h[2])]


def decode_live_secure(aesgcm, data: bytes) -> tuple[tuple, int, list[Sample]]:
    h = HEADER.unpack_from(data, 0)
    head_len = HEADER.size + LIVE_COUNTER.size
    if h[0] != VERSION or len(data) != head_len + SAMPLE.size * h[2] + GCM_TAG_LEN:
        raise ProtocolError("bad length/version")
    (counter,) = LIVE_COUNTER.unpack_from(data, HEADER.size)
    plain = aesgcm.decrypt(gcm_nonce(h[3], h[4], counter), data[head_len:], data[:head_len])
    return h, counter, [Sample.unpack_from(plain, i * SAMPLE.size) for i in range(h[2])]
