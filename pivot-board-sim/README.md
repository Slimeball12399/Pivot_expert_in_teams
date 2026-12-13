# Pivot board simulator

A software stand-in for the ESP32 balance board, made by the embedded team.
It speaks the board protocol to our server exactly like the real firmware
should, so the server side (TCP gateway and UDP receiver) can be built and
tested without a board. It also has a small web UI to watch what it sends and
to inject faults.

It speaks **wire format v2**, the secure proposal (TLS, live key, AES-GCM),
not the v1 format of the original server implementation guide. See
"Protocol v2" below for what differs.

| File | What it is |
|---|---|
| `esp32_sim.py` | The simulator: one board, its connection to the server, the web UI |
| `run_boards.py` | The Docker entrypoint: one `esp32_sim.py` per board (see "Several boards") |
| `wire_v2.py` | The wire format: frame and packet layouts, encode/decode helpers. Reusable on the server side |
| `ui.html` | The web UI, served by the simulator on port 8088 (the next boards on 8089, 8090, ...) |
| `Dockerfile` | Image to run it in Docker |

## Quick start

### Docker (Windows, Docker Desktop)

From this folder:

```powershell
docker build -t pivot-board-sim .
docker run --rm -p 8088:8088 -e SIM_HOST=host.docker.internal -e SIM_BENCH=1 pivot-board-sim
```

Then open http://127.0.0.1:8088 for the UI.

- `SIM_HOST=host.docker.internal` points the simulator at your PC, where the
  server runs. If the server runs in Docker Compose instead, either keep this
  (the server's ports are published on the host) or put the simulator on the
  same Compose network and use the service name.
- `SIM_BENCH=1` is the plain mode for local development (see "Modes").
- Options without an environment variable are passed after the image name,
  for example `docker run ... pivot-board-sim --loss 0.1 --motion still`.
  With several boards they apply to every one.

### Several boards

Give `SIM_DEVICE_ID` and `SIM_TOKEN` comma-separated lists, paired in order:
the first number with the first token, and so on. Each must match a board on
the server.

```env
SIM_DEVICE_ID=1234567890,2233445566,3344556677
SIM_TOKEN=tokenA,tokenB,tokenC
```

`run_boards.py` (the image's entrypoint) starts one simulator per board, each
with its own UI port counting up from `SIM_UI_PORT`: http://127.0.0.1:8088,
:8089, :8090. Every log line starts with `[board <number>]`. If the lists
have different lengths it stops straight away. A board that crashes is logged
and the others keep running; stopping the container stops them all.
`docker-compose.yml` publishes 8088 to 8097 (10 boards); for more, widen that
range. With `docker run`, publish the range yourself: `-p 8088-8090:8088-8090`.

### Without Docker

```powershell
pip install -r requirements.txt
python esp32_sim.py --bench
```

`cryptography` is only needed for secure mode; bench mode runs on the standard
library alone.

## Modes

The mode is fixed for the whole run, like a firmware build. It never switches
at runtime and never falls back.

| | Bench (`--bench`, `SIM_BENCH=1`) | Secure (default) |
|---|---|---|
| TCP 9001 | plain | TLS; the certificate must match `--server-name` |
| UDP 9000 LIVE | signed with HMAC (token) | encrypted with AES-256-GCM (live key from STATE) |
| HELLO | flag bit 1 set ("bench build") | flag bit 1 clear |
| Token checks | on | on |

Secure mode against a local server needs a certificate the simulator trusts:

- `--ca-file dev-ca.pem` (`SIM_CA_FILE`): trust your own dev CA, for example
  one made with `mkcert`. The server's certificate must be for the name in
  `--server-name`.
- `--insecure-skip-verify` (`SIM_INSECURE_SKIP_VERIFY=1`): TLS without checking
  the certificate. Development only.

## Configuration

| Option | Environment | Default | Meaning |
|---|---|---|---|
| `--device-id` | `SIM_DEVICE_ID` | 1 | The board's numeric id (in Docker: a comma-separated list for several boards) |
| `--token` | `SIM_TOKEN` | `demo-token-1` | The board's token (HMAC key), as text; it is used as its UTF-8 bytes (in Docker: one per board, comma-separated) |
| `--host` | `SIM_HOST` | `127.0.0.1` | Server address to connect to |
| `--server-name` | `SIM_SERVER_NAME` | `pivot.donatotvos.com` | TLS name (SNI) the certificate must match |
| `--tcp-port` | `SIM_TCP_PORT` | 9001 | TCP gateway port |
| `--udp-port` | `SIM_UDP_PORT` | 9000 | UDP live port |
| `--bench` | `SIM_BENCH=1` | off | Bench mode |
| `--ca-file` | `SIM_CA_FILE` | none | CA bundle instead of the system roots |
| `--insecure-skip-verify` | `SIM_INSECURE_SKIP_VERIFY=1` | off | TLS without certificate check (dev only) |
| `--ui-host` / `--ui-port` | `SIM_UI_HOST` / `SIM_UI_PORT` | `127.0.0.1` / 8088 | Web UI; port 0 turns it off. The Docker image sets the host to `0.0.0.0`; with several boards it is the first one's port |
| `--motion` | | `balance` | `balance` (a person balancing, realistic), `sway` (fixed sine waves) or `still` |
| `--sway-mm` | | 30 | `sway`: amplitude; `balance`: how restless the person is |
| `--reaction-ms` | | 300 | `balance`: how late the person reacts to the board tipping |
| `--tilt-speed` | | 2 | `sway`, `still` or a manual CoP: how fast the board turns, degrees per second for every 100 mm the weight is off centre. Centred weight stops it where it is (it doesn't level out by itself). Also a slider in the UI |
| `--tilt-lag-ms` | | 500 | The same board's inertia: about how long it takes to get going or to stop. Also a slider in the UI |
| `--weight-kg` | | 75 | Body weight on the board |
| `--loss` | | 0 | Fraction of UDP packets to drop |
| `--ack-loss` | | 0 | Fraction of ACKs to ignore |
| `--live-per-packet` | | 5 | Samples per UDP LIVE packet |
| `--wifi-drop-at` / `--wifi-drop-for` / `--wifi-drop-repeat` | | off / 8 / 0 | Drop Wi-Fi after N s, for N s, repeating every N s |
| `--clock-offset-ms` | | 0 | Board clock error |
| `--ring-samples` | | 2000 | Buffer size (2000 = 20 s at 100 Hz) |
| `--max-batch` | | 500 | Max samples per BATCH |
| `--calib-deg` | | 3 | Calibration tilt amplitude |
| `--powersave` | | off | Report Wi-Fi power save in HELLO |

## The balance model (`--motion balance`)

The default motion simulates a person standing on the board, so the stability
measures behave like they would on a real board:

- **The board** tips toward the person's weight (centre of pressure plus the
  board's disturbance) and, left alone, falls further, up to its stop at
  4 degrees each way.
- **The person** sees the board late (`--reaction-ms`) and moves their weight
  the other way, with a short muscle lag. Slow random weight shifts
  (breathing, talking, fidgeting; `--sway-mm`) keep them wobbling.
- **Active mode:** the person feels the board's disturbance push through the
  feet, just as late, and mostly leans against it. Difficulty then sets how
  hard it is: with the defaults about 80% of the time near level at
  difficulty 1, 50% at 3 and 20% at 5.

So the tilt lags the weight, the weight is sometimes on the side the board is
tipping to, and the time until the person pushes back follows the reaction
setting. With the defaults: about 0.5 degree tilt SD, about 80% of the time
within a third of the maximum tilt, about 20 mm/s centre-of-pressure speed.
The numbers (`BAL_*` in `esp32_sim.py`) are tuned to look plausible, not
measured on a real board. A manual centre of pressure still tips the board in
this mode. `sway` and `still` work as before: tilt is the centre of pressure
times 0.04, at the same moment.

## What the simulated board does

1. Connects to the server over TCP (TLS in secure mode) and waits for NONCE.
2. Answers with HELLO: `device_id`, `boot_id`, firmware version, flags, and
   `HMAC-SHA256(token, nonce + fields)`.
3. Waits up to 10 s for STATE, which registers it. STATE sets recording
   (`stream_on`), batch interval, sample rate, mode (passive/active),
   difficulty (1 to 5) and, in secure mode, the live key.
4. Samples at a fixed 100 Hz all the time. While `stream_on`:
   - every sample goes into a 20 s ring buffer and is sent in BATCH frames over
     TCP every batch interval, signed with the token; samples are freed only
     when ACKed, and resent after a reconnect;
   - every 5 samples go out as one UDP LIVE packet.
5. Sets its clock from the first PING and answers every PING with PONG.
6. Answers STATUS_REQ with STATUS (the alive poll).
7. Runs commands: `CALIBRATE` (code 2: tilts 3 degrees left/right, then
   front/back, 1 s each, then a CALIBRATION_RESULT event) and `CLEAR_FAULT`
   (code 7). Every CMD gets exactly one CMD_RESULT; a repeated `cmd_id` is
   answered from its dedup table without running again. Other codes answer
   `UNKNOWN_CMD`.
8. Sends events: STATE_CHANGED, CMD_RESULT, CALIBRATION_RESULT, FAULT.
9. Reconnects when the server is silent for 15 s, when no STATE comes within
   10 s, or when the connection drops.

In active mode it drifts four load-cell offsets (in % of body weight) towards
random targets; difficulty sets the limit (5 % to 25 %), the speed and the
hold time. They are sent as one disturbance vector.

## Protocol v2: what differs from the server guide (v1)

Everything is little-endian and packed. `wire_v2.py` is the reference.

| | v1 (guide) | v2 (simulator) |
|---|---|---|
| Header | version 1 | version 2, same 12-byte layout |
| Sample | 36 B: raw load cells (kg), roll, pitch, actuator, mode, flags | 28 B: centre of pressure x/y (0.1 mm), roll/pitch (0.01 deg), disturbance vector x/y (0.1 mm), op_state, difficulty, flags |
| STATE | 5 B: stream_on, batch_ms, rate | 39 B: stream_on, batch_ms, rate, mode, difficulty, live_key[32] |
| HELLO flags | bit 0 power save | bit 0 power save, bit 1 bench build |
| UDP LIVE | header, samples, 8 B HMAC | bench: same as v1. Secure: header, counter u32, AES-GCM(samples), 16 B GCM tag |
| BATCH | header, samples, 8 B HMAC | the same, in both modes (inside TLS in secure mode) |
| Calibration | `START_CALIBRATION` | `CALIBRATE` (code 2); CALIBRATION_RESULT args: ok, reason, roll offset, pitch offset |
| Alive poll | proposal | STATUS_REQ (10) / STATUS (11) included |
| New flag | | bit 5 `CALIBRATING` |

Secure UDP LIVE in detail: the 12-byte header plus the 4-byte counter are
readable but authenticated (AES-GCM associated data). The GCM nonce is
`device_id | boot_id | counter` (3 x u32). The counter restarts at 0 whenever a
new live key arrives, so a nonce is never reused with the same key. The server
decrypts with `wire_v2.decode_live_secure`, and bench packets with
`wire_v2.decode_message`.

`HALF_SPAN_MM` (200 mm, used for the centre of pressure) is a placeholder until
the real board geometry is known, and the server must use the same value.

## Web UI

http://127.0.0.1:8088 shows the connection state, op state, buffer and ACKs,
the current sample and a live log. You can:

- switch centre of pressure, IMU and disturbance between simulated and manual
  values (sliders);
- set UDP loss, ACK loss, samples per LIVE packet, clock error and body weight;
- inject faults: Wi-Fi drop for 8 s or 30 s (30 s overflows the 20 s buffer
  and leaves a gap), drop the TCP connection, reboot (new `boot_id`), sensor
  fault, clear fault.

The same is available as a small JSON API: `GET /api/state?since=<log id>`,
`POST /api/settings`, `POST /api/action` with
`{"action": "wifi_drop" | "drop_conn" | "reboot" | "fault" | "clear_fault"}`.

## Using it with the Pivot server

The server side does not exist yet: nothing in `Server/` listens on TCP 9001
or UDP 9000, so the simulator keeps retrying (`TCP connect failed`) until the
gateway is built. To test against it:

1. Run the gateway locally with a plain listener in bench mode, on the ports
   the simulator uses (9001 TCP, 9000 UDP).
2. Give the server a device with the same id and token as the simulator, for
   example `device_id = 1`, token `demo-token-1`, marked as allowed to connect
   without TLS.
3. Start the simulator in bench mode with `SIM_HOST=host.docker.internal`.
4. Send STATE with `stream_on = 1` to see BATCH frames and LIVE packets arrive.

Ports to keep in mind: `Server/docker-compose.yml` publishes 9000/udp and 9001
on the host for the `server` container, so a gateway on the host and that
container can't both use them at the same time. The UI's 8088 doesn't clash
with anything in the Pivot stack.

For secure mode locally, put a dev certificate for the `--server-name` in front
of the gateway (NGINX or the gateway's own TLS) and start the simulator with
`--ca-file`.

## Notes

- Some comments still use the path from the embedded repo: the `Dockerfile`
  says `docker build -t pivot-board-sim simulator` and `esp32_sim.py` says
  `python simulator/esp32_sim.py`. Here the folder is `pivot-board-sim`, so
  build with `.` from inside it (or `pivot-board-sim` from the repo root) and
  run `python esp32_sim.py`.
- `wire_v2.py` mentions a `realtime` server and `protocol/telemetry.py` that
  still speak v1. Those are not in this repository.
