# Board ↔ server protocol (wire v2)

The release build speaks the same protocol as the networking simulator
(`pivot-board-sim/wire_v2.py`, `esp32_sim.py`, branch `networking-simulator`). Code:
`src/protocol/wire_format.h` (layouts), `src/telemetry/packet_codec.*` (encode),
`src/net/gateway_client.*` (TCP session), `src/net/udp_live.*` (UDP LIVE),
`src/net/transport.cpp` (plain TCP / TLS). All integers little-endian.

## Two modes

| | Secure (default, `NET_SECURE_DEFAULT`) | Plain / bench |
|---|---|---|
| TCP | TLS, server certificate checked against ESP-IDF's public CA bundle for `pivot.donatotvos.com` (SNI too); the wall clock comes from SNTP first | plain TCP |
| HELLO flags | – | `BENCH` (2) |
| STATE | must carry a non-zero 32 B live key | live key ignored |
| UDP LIVE | `header | counter u32 | AES-256-GCM(samples) | tag 16` | `header | samples | HMAC tag 8` |
| BATCH | HMAC tag 8 (inside TLS) | HMAC tag 8 |

Switch on the web page (Session → Game server → Use TLS / Use plain TCP); stored in NVS
(`net_secure`), the board reconnects at once in the new mode.

GCM: key = STATE's live key, nonce = `device_id | boot_id | counter` (3 × u32), AAD = header +
counter. The counter restarts at 0 for each new key.

## Sample (28 B, `<QIhhhhhhBBH`)

| Field | Type | Unit |
|---|---|---|
| t_us | u64 | server time (offset from PING), µs |
| seq | u32 | per boot, +1 per sample (100 Hz, every control tick) |
| cop_x, cop_y | i16 | 0.1 mm from the centre, x right, y front; before disturbance |
| roll, pitch | i16 | 0.01°; roll + = right side down, pitch + = front side down |
| dist_x, dist_y | i16 | 0.1 mm, disturbance vector |
| op_state | u8 | 0 BOOT … 10 OTA (see below) |
| difficulty | u8 | 0, 1..5 |
| flags | u16 | 1 sensor fault, 2 cell saturated, 4 clock unsynced, 8 queue dropped, 16 disturbance, 32 calibrating |

Message (LIVE / BATCH): header 12 B `<BBHII` = version 2, type (1 LIVE, 2 BATCH), count,
device_id, boot_id; then `count` samples; then the tag.

## TCP frames

`u32 length | u8 type | payload`, length counts type + payload. Server frames over 600 B are a
protocol error.

| Type | Name | Dir | Payload |
|---|---|---|---|
| 1 | NONCE | S→B | 16 B |
| 2 | HELLO | B→S | `<IIHB` device_id, boot_id, fw, flags (1 Wi-Fi power save, 2 bench) + HMAC-SHA256(token, nonce + fields) |
| 3 | STATE | S→B | 39 B `<BHHBB32s` stream_on, batch_interval_ms, rate_hz, mode (0 passive, 1 active), difficulty, live key |
| 4 | BATCH | B→S | a BATCH message |
| 5 | ACK | S→B | `<II` boot_id, seq |
| 6 | PING | S→B | t1 u64 |
| 7 | PONG | B→S | t1, t2, t3 u64 |
| 8 | CMD | S→B | `<IB` cmd_id, cmd (2 CALIBRATE, 7 CLEAR_FAULT) |
| 9 | EVENT | B→S | `<QIB` t_us, seq_at, event + args |
| 10 | STATUS_REQ | S→B | poll_id u32 |
| 11 | STATUS | B→S | `<IBHIbBHIHH` poll_id, op_state, fault, uptime_s, rssi, stream_on, unacked, last_acked_seq, free_heap_kb, fw |

Events: 1 STATE_CHANGED `<BB` from, to · 2 CMD_RESULT `<IBB` cmd_id, ok, reason ·
3 CALIBRATION_RESULT `<BBhh` ok, reason, roll offset, pitch offset (0.01°) · 4 FAULT `<H` code.
Reasons: 0 OK, 1 INVALID_STATE, 2 BAD_ARGS, 3 UNKNOWN_CMD, 4 BUSY, 5 NOT_IMPLEMENTED, 6 FAILED.
Events are sent once, only while registered (not buffered), as in the simulator.

## Session

```mermaid
sequenceDiagram
    participant B as Board
    participant S as Server
    B->>S: connect (TLS or TCP)
    S->>B: NONCE
    B->>S: HELLO
    S->>B: STATE (within 10 s, else reconnect)
    loop registered
        B-->>S: UDP LIVE (5 samples / 50 ms, while stream_on)
        B->>S: BATCH every batch_interval_ms (everything not ACKed)
        S->>B: ACK
        S->>B: PING → B->>S: PONG
        S->>B: CMD → B->>S: EVENT CMD_RESULT (+ CALIBRATION_RESULT)
        S->>B: STATUS_REQ → B->>S: STATUS
    end
```

- Reconnect backoff 0.5 s doubling to 5 s; 15 s without any server byte = dead link.
- After (re)registering the board resends every unACKed sample of this boot.
- The ring (1000 samples, 10 s) records only while STATE has stream_on (otherwise samples are
  discarded), and keeps recording during an outage; when it overflows the next sample carries `QUEUE_DROPPED`.
- `t_us` is the server's clock from the first PING; before that samples carry `CLOCK_UNSYNCED`.
- A repeated cmd_id (last 64 kept) is not run again; its CMD_RESULT is sent again.

## Op state (board side)

BOOT → SELF_TEST → IDLE (or FAULT `SELF_TEST_FAILED` if the IMU and all four load cells are not
up within 8 s). Then: FAULT while a fault is latched, CALIBRATING while homing runs, ACTIVE / PASSIVE
while STATE has stream_on (by mode), IDLE otherwise.

- **CALIBRATE** = the custom homing at 60 % speed: settle, tare the load cells, zero the encoders
  (the IMU level is not changed), then tilt to `HOMING_CUSTOM_DEG` (4 / 2 / 4 / 3.5°) and record
  the limits. BUSY if homing already runs; INVALID_STATE before the self-test ends, while faulted,
  or when homing cannot start (no IMU data, actuator fault). At the end: CALIBRATION_RESULT (ok +
  the stored IMU level offsets); a good one saves tare and scale to NVS.
- **CLEAR_FAULT**: clears the E-stop latch and actuator faults; INVALID_STATE if the cause is
  still there.
- PASSIVE: the platform tilts toward the person's CoP (Follow load), and needs valid load cells.
  ACTIVE: the same, on the loads with the disturbance added (offset × body weight per cell), so
  the person has to lean against it. Both need homed; the speed cap depends on the level
  (`SESSION_UMAX_BY_LEVEL`).
- The web page's jog / Follow / Home always take priority over the session.
