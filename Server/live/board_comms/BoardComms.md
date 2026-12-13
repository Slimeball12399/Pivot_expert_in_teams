# Board communication

How the server talks to the Pivot balance boards: setting a board up, the
gateway in the live process, and how it connects to the rest of `live`.
Built so far (Dec 2026): the board model, `core/services/BoardsService.py`,
the board API, and the gateway's connection part (`live/Services/BoardService.py`:
handshake, keep-alive, BATCH/ACK and LIVE, written to the log only; streaming
starts straight after HELLO until sessions are wired in). The protocol is wire format v2 from the
embedded team, as spoken by the simulator: `pivot-board-sim/wire_v2.py` is the
reference for every frame and packet layout.

## What is sent, and how it is kept safe

UML sequence diagram: solid arrows are requests, dashed arrows are replies,
open arrowheads are one-way streams. Each phase starts with what protects it.
In bench mode (`BOARD_ALLOW_INSECURE`) TCP is plain instead of TLS, and UDP
LIVE is signed with the token instead of encrypted.

```mermaid
sequenceDiagram
    participant B as Board
    participant M as Mobile app
    participant S as Server

    Note over B,S: 1. Setup<br/>Token: 32 random bytes, made by the server, stored encrypted<br/>Shown once, only to a logged-in admin, never sent over the network again
    M->>S: POST /api/boards/ (admin)
    S-->>M: number + token (once)
    M->>B: number + token + Wi-Fi (close range)

    Note over B,S: 2. Handshake, TCP 9001<br/>TLS: the board knows it is the real server<br/>Nonce: a recorded HELLO can't be replayed<br/>HMAC: proves the board has the token, without sending it
    B->>S: connect (TLS)
    S-->>B: NONCE (16 random bytes)
    B->>S: HELLO: number, boot_id, firmware, flags + HMAC(token, nonce + fields)
    S-->>B: STATE: stream on/off, mode, difficulty, live key

    Note over B,S: 3. Session, the same TCP link<br/>Everything inside TLS, every BATCH signed with the token<br/>ACK only after the samples are stored
    S->>B: STATE, CMD, PING, STATUS_REQ
    B->>S: BATCH: samples + HMAC(token)
    S-->>B: ACK: last stored sample number
    B->>S: PONG, STATUS, EVENT (CMD_RESULT, CALIBRATION_RESULT, FAULT)

    Note over B,S: 4. Live view, UDP 9000, one way, never ACKed<br/>AES-GCM with the live key from STATE: encrypted and tamper-proof<br/>Counter in every packet: old packets can't be replayed
    B-)S: LIVE: 5 samples every 50 ms
```

## Setting a board up

1. An admin adds the board in the mobile app: `POST /api/boards/` with the
   studio (and the Wi-Fi network if known).
2. The server picks the board's **number** (a random u32, 1 to 2^32 - 1, the
   `device_id` on the wire) and its **token** (32 random bytes as 64 hex
   characters), and returns both. This is the only response with the token.
3. The mobile app puts the number, the token and the Wi-Fi details on the
   board.
4. From then on the board connects to the gateway by itself whenever it is on.

The board can be changed (`PATCH`: studio, wifi) and removed (`DELETE`, not
while it is in a live session). Admins only; boards are shared, not owned by
one trainer.

### The token

- It is the board's HMAC key: HELLO, every BATCH and (bench mode) every UDP
  LIVE packet are signed with it.
- Used as its **text** (`token.encode()`), not as the 32 decoded bytes, the
  same as the simulator. The firmware must do the same.
- Stored **encrypted**, not hashed: the gateway needs the token itself to
  check the signatures. `Board.token` is a property that encrypts on set and
  decrypts on read (Fernet, `BOARD_TOKEN_KEY` in `.env`); the column is
  `token_encrypted`.
- `BOARD_TOKEN_KEY` must never change once boards exist: the stored tokens
  could not be read any more and every board would need setting up again.

### Secure and bench mode

One switch for the whole server: `BOARD_ALLOW_INSECURE` in `.env`.

| | Secure (default) | Bench (`BOARD_ALLOW_INSECURE=True`) |
|---|---|---|
| TCP | TLS, done by NGINX | plain, straight to the gateway |
| UDP LIVE | AES-256-GCM with the live key from STATE | HMAC with the token |
| Where | the VPS | local development: the simulator (`SIM_BENCH=1`), boards on the bench |

A board says which build it runs in HELLO (flag bit 1 = bench), and it must
match the switch: a bench board on a secure server and a secure board on a
bench server are both refused. Bench mode is never used on the VPS: it is
readable on the network (no TLS, the live key isn't used), which is fine for
local testing only.

### TLS by NGINX

The gateway itself only speaks plain TCP; Django and `live` never handle TLS.
On the VPS, NGINX's `stream` module takes the boards' TLS on 9001 with the
site's certificate and passes the connection on to `live`. In Docker the
gateway's TCP port is published only on this machine (`BOARD_TCP_PUBLISH`,
default `127.0.0.1:9101`), so a board can't get around TLS. UDP 9000 is
published straight from `live`: it is encrypted with the live key already.

```nginx
stream {
    server {
        listen 9001 ssl;
        ssl_certificate     /etc/letsencrypt/live/pivot.donatotvos.com/fullchain.pem;
        ssl_certificate_key /etc/letsencrypt/live/pivot.donatotvos.com/privkey.pem;
        proxy_pass 127.0.0.1:9101;
    }
}
```

Firewall (ufw): 9001/tcp and 9000/udp open. The hop from NGINX to `live` is
plain but stays on the server, so the live key in STATE is never readable on
the network.

## The gateway lives in `live`

TCP and UDP are handled by the live process (`run_live`), not by Django:

- **Latency.** A UDP LIVE packet goes straight out on the session's WebRTC
  data channels, in the same process, so the live display stays inside the
  50 ms limit.
- **Same event loop.** aiortc is asyncio; the TCP server and the UDP socket
  run on the same loop.
- **State in memory**, like the WebRTC connections: no database model for
  connections.

It is one class, `BoardService` (a class because it owns state), made once in
`live/runtime.py` next to `CONNECTIONS` and closed in `runtime.close()`. The
process still runs with exactly one uvicorn worker: a second one would have
its own empty state and could not bind the same ports.

### What it holds

A dict `board id -> BoardConnection`, keyed by board, not by session: a board
connects as soon as it is on and stays connected across sessions; WebRTC
connections only exist for a session. Each `BoardConnection` has:

- the TCP writer
- `boot_id` (changes on every reboot)
- the live key (secure mode)
- the last ACKed sample number
- the session it streams for, if any

The board dials in; the server only listens: one TCP server on 9001 and one
UDP socket on 9000 for every board, started when the process starts. A UDP
packet is matched to its board by the `device_id` and `boot_id` in its header.

### TCP (9001)

1. **NONCE -> HELLO.** The server sends a random nonce; the board answers with
   its number, `boot_id`, firmware version, flags and an HMAC over them with
   its token. Checked against `Board.token`. On success: `firmware_version`
   and `last_online_at` are saved.
2. **STATE.** The server sends `stream_on`, batch interval, sample rate, mode
   (passive/active), difficulty (1-5) and, in secure mode, a fresh live key.
   No STATE within 10 s and the board reconnects. Sent again whenever
   something changes (session starts or ends, mode or difficulty changes).
3. **BATCH -> ACK.** While streaming, the board buffers every sample (20 s at
   100 Hz) and sends the unsent ones in a BATCH every batch interval. The
   server stores them and then ACKs `(boot_id, last stored sample number)`;
   the board frees everything up to that number. **ACK only after the samples
   are stored**: acknowledged samples are gone from the board. After a
   reconnect the board resends everything not ACKed; if it was cut off for
   more than 20 s the buffer overflowed and the next sample carries
   `QUEUE_DROPPED`.
4. **PING / PONG.** Clock sync (the board sets its clock from the first PING)
   and keep-alive: a board that hears nothing for 15 s reconnects.
5. **STATUS_REQ / STATUS.** The alive poll: op state, fault, Wi-Fi signal,
   buffer state.
6. **CMD -> CMD_RESULT.** `CALIBRATE` (2) and `CLEAR_FAULT` (7). Every CMD gets
   exactly one CMD_RESULT; a repeated `cmd_id` is answered without running
   again. Calibration ends with a CALIBRATION_RESULT event, which sets
   `calibrated_at`. The board corrects its own roll and pitch with the
   result, so the offsets it reports are not kept (to confirm with the
   embedded team).
7. **EVENT.** STATE_CHANGED, CMD_RESULT, CALIBRATION_RESULT, FAULT.

### UDP (9000)

LIVE packets: a few samples each (5 by default), never ACKed. Lost ones are
skipped; the complete record comes through BATCH. Checked (HMAC in bench mode,
AES-GCM in secure mode) and passed on to the board's session.

### A sample

Centre of pressure x/y (mm, measured before the disturbance), roll/pitch
(degrees), disturbance vector x/y (mm, 0 when passive), op state, difficulty,
flags, the board's clock (`t_us`) and a sample number per boot. 100 Hz.

## How it works with the rest of `live`

Everything is in one process on one event loop, so the services call each
other directly, wired in `runtime.py` like `AUDIO`, `FEEDBACK` and
`CONNECTIONS` already are. No queue, no HTTP in between.

1. **Board samples -> screens.** `BoardService` gets `CONNECTIONS.connections`
   (like `FeedbackService`) and sends each LIVE packet's samples out on the
   session's data channels as soon as it arrives.
2. **Session start / end -> board.** When a session goes live, Django already
   calls `live`; that view also calls `BOARDS.session_started(session_id,
   board_id)`, which links the board to the session and sends STATE with
   `stream_on`. `CONNECTIONS.on_session_closed` becomes one function in
   `runtime.py` that calls `FEEDBACK.close_session` and then
   `BOARDS.session_closed` (STATE with `stream_on` off).
3. **Trainer commands -> board.** E.g. calibrate: it arrives on the data
   channel like start/pause/resume; `CommandsService` calls
   `BOARDS.send_command(board_id, CALIBRATE)`.
4. **Board events -> screens.** Disconnected, reconnected, fault, calibration
   done: `BoardService` sends a `board_status` message on the session's data
   channel, so the live page can show "board offline" or "calibrating".

No locks: one event loop, and a data channel `send()` only buffers. Don't
`await` between checking a board's state and changing it.

Deleting a board (`DELETE /api/boards/<id>/`) should also close its open
connection in `live`; otherwise it stays connected until it reconnects and is
refused.

## Open points

- **Stability analysis timing.** A talk's last samples reach the database up
  to one batch interval (2 s) after the talk ends, at most 5 s
  (`CLOSING_SECONDS` in `BoardService`). When the stability analysis is
  built, its task is enqueued with a delay (`run_after`, about 6 s after the
  talk ends), so it reads a complete talk; the voice analysis starts at once.
- **NGINX on the VPS.** The `stream` block above isn't set up yet.
- **Where BATCH samples are stored.** The `timeseries` container
  (TimescaleDB) is in `docker-compose.yml`; the table and how Django writes
  to it are not decided. The gateway can't ACK properly until they are.
- **Board size.** `HALF_SPAN_MM` (200 mm) in `wire_v2.py` is a placeholder
  until mechatronics gives the real geometry.

## Testing with the simulator

`pivot-board-sim` is the embedded team's stand-in for a board. Locally there
is no NGINX, so the simulator runs in bench mode straight against the gateway.

1. `BOARD_ALLOW_INSECURE=True` in `Server/.env`.
2. A board matching the simulator's defaults (number 1, token `demo-token-1`):
   ```powershell
   python manage.py shell -c "from core.models import Board; Board.objects.create(id=1, studio='Bench', token='demo-token-1')"
   ```
   Or add one through the API and put its number and token in the
   simulator's `.env`.
3. Start the live process with `python manage.py run_live`. The log shows
   `Board gateway on TCP 9001 and UDP 9000, bench boards only`. (The `live`
   container publishes TCP on 127.0.0.1:9101 instead: for it, set
   `SIM_TCP_PORT=9101`, or `BOARD_TCP_PUBLISH=9001` in `Server/.env`.)
4. In `pivot-board-sim/.env`: `SIM_BENCH=1` and
   `SIM_HOST=host.docker.internal`, then `docker compose up --build` there;
   its UI is on http://127.0.0.1:8088.
5. The live process's log shows the board connecting, a BATCH every 2 s and
   one LIVE line a second.
