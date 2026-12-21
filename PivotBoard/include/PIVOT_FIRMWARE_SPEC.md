# PIVOT board firmware: spec for Claude Code

Read this whole file before writing code. It contains every decision made so far.
Items marked **OPEN**, **DEFERRED** or **CONFLICT** are not settled. Build them as stubs or behind
interfaces, and never invent a final answer for them.

Live decision table (source of truth if this file and the sheet disagree):
https://claude.ai/artifact/QgayVzXLqPRGSujgRRY18k

---

## 1. Project context

- **PIVOT** (Postural Improvement and Vocal Optimization Trainer) is an actuated balance board
  used while practising public speaking. It's an SDU Expert in Teams (EXT F26) project with
  AllGoodSpeakers.
- Modes:
  - **Passive**: the platform measures centre of pressure (CoP), sway and movement.
  - **Active**: the platform is actuated to disturb the user's balance.
- This firmware runs on an **ESP32**. It reads the sensors, runs the (already written)
  balancing algorithm, adds disturbances in active mode, and streams telemetry to the server.
- Heavy analysis (stability score, voice) happens on the server (Django + `realtime` asyncio
  service + TimescaleDB). The board only measures, controls, and moves data.
- Relevant report requirements:
  - Live feedback latency must be under 250 ms, and never over 500 ms.
  - Actuated tilt range is ±3°.
  - Telemetry rate is 50–100 Hz.
  - Movement must be electronically speed-limited.
  - Actuators are self-locking.
  - The team follows MISRA C/C++ as a guideline.
- Repos:
  - Team monorepo: https://github.com/Slimeball12399/Pivot_expert_in_teams (Server/, MobileApp/,
    Electrical files/ with the KiCad schematic, docs/).
  - **Telemetry reference implementation (the wire protocol the firmware must match):**
    https://github.com/kikosolovic/telemetry-example-expertinteams. Read `protocol/telemetry.py`,
    `realtime/gateway.py`, `realtime/udp.py` and `simulator/esp32_sim.py`. The simulator is a
    Python model of exactly what this firmware must do on the network.

## 2. Hardware (from `Electrical files/Wiring diagram/Wiring diagram.kicad_sch`)

| Part | Use | Notes |
|---|---|---|
| ESP32-DEV-38P (WROOM-32) | MCU | Dual core, about 320 KB RAM, assume **no PSRAM**, 4 MB flash |
| 4 × Phidgets 3135 50 kg load cells | Weight per quadrant | Order everywhere: **FL, FR, BL, BR** |
| 4 × NAU7802 (Adafruit 4538) | 24-bit ADC, one per cell | All share I²C address 0x2A, so they go **behind the mux** |
| TCA9548A I²C mux (SparkFun 16784) | Selects which NAU7802 is on the bus | Address 0x70 default |
| **Real IMU (roll + pitch)** | Platform tilt | The schematic still shows an MMA8451 (accelerometer only). Decision: a real IMU is used. Put it behind an `Imu` interface; the exact part is still TBD |
| 2 × linear actuators with encoders | Pitch axis and roll axis | Incremental encoders |
| DFRobot DFR0601 | Dual motor driver (PWM) | **DEFERRED**: the drivers haven't arrived yet. Stub the actuator layer |
| Physical E-stop | Safety | Exists. Wire it to an input and treat it as the highest-priority fault |
| HRP-300-24 + 5 V 90 W PSU | Power | |

**No buttons and no LEDs** (ground LEDs are deferred). All pin numbers go in `include/pins.h` as
`TODO` placeholders. The schematic has no net labels, so ask the user for the actual GPIOs.

## 3. Decisions (summary)

| Area | Decision |
|---|---|
| Framework | **Arduino core on PlatformIO**. Envs: `release`, `debug` (web debug UI on). No simulator env for now |
| Cores | **Core 0:** Wi-Fi/BLE stacks, gateway TCP client, UDP sender, web debug server, OTA. **Core 1:** both state machines, sensor reading, safety checks, disruption generator, balancing, actuator output |
| State machines | Two separate ones: **connectivity** and **operation** (section 6) |
| Control/sample rate | **100 Hz fixed rate** |
| Balance algorithm | Already written (outside this repo). Fixed-rate step with roll, pitch and loads as inputs. **OPEN**: mechatronics will give the exact signature, so wrap it behind `IBalanceAlgo` |
| Packet format | **Binary wire format v1** from the telemetry-example repo, byte for byte |
| Live UDP | **5 samples per packet every 50 ms** (needs a server change, section 7.3) |
| Timestamps | Every sample carries `t_us` and `seq`. `(boot_id, seq)` is unique |
| Reliable path | Raw TCP, `BATCH`/`ACK` on one persistent gateway connection. **OPEN**: the user considered upload only at session end. Implement **continuous BATCH every `batch_interval_ms` from STATE (default 2000)**, because a 30 s buffer can't hold a whole session |
| Outage buffer | **30 s RAM ring buffer**: 3000 samples × 36 B ≈ 108 KB, **statically allocated at boot** |
| Clock | Board takes its time from the server: it sets its epoch from the first `PING`, then answers PING/PONG. **No SNTP** |
| Provisioning | **Espressif `wifi_prov_mgr` over BLE**, called through the ESP-IDF API from Arduino |
| BLE policy | Section 9 |
| Config | **NVS (Preferences), unencrypted**, with a schema version and defaults |
| Commands | Come from the server (and the phone through the server, see CONFLICT in 13). They **run when they arrive; whichever arrives first wins**. Deduplicate by command id |
| Disruption offsets | **% of body weight**, random per cell, random duration within limits |
| Calibration | Rotate the platform **360° around the pivot at max tilt**, mapping IMU and load-cell response in every direction |
| Actuator homing | **DEFERRED** (no drivers yet). Keep the hook in the calibration sequence |
| Safety thresholds | **DEFERRED**. Build the `SafetyMonitor` skeleton plus the E-stop now |
| Transport security | **Plain TCP + HMAC tags** for now. TLS (`WiFiClientSecure` with a pinned CA) later. Keep the socket behind an interface so it can be swapped |
| Wi-Fi power save | **Off** (`WiFi.setSleep(false)`) |
| Web debug page | **Yes** (debug env or config flag) |
| OTA | **Yes**: server-triggered HTTP pull, allowed **only in IDLE** |
| LEDs, simulator | **DEFERRED** |

## 4. File structure

```
pivot-firmware/
  platformio.ini              # envs: release, debug; board_build.partitions = min_spiffs.csv
  include/
    pins.h                    # all GPIOs, TODO placeholders
    build_config.h            # rates, buffer sizes, feature flags (WEB_DEBUG, ...)
    version.h                 # FW_VERSION (u16, sent in HELLO)
  src/
    main.cpp                  # only: init config, create tasks, start
    app/
      op_state_machine.{h,cpp}    # operation SM (core 1)
      conn_state_machine.{h,cpp}  # connectivity SM (core 0)
      events.h                    # event/command enums shared by both
      command_handler.{h,cpp}     # validates CMD, dedupes by id, posts to op SM queue
    hal/
      load_cells.{h,cpp}      # 4× NAU7802 through TCA9548A, raw → kg with calibration
      imu.{h,cpp}             # IImu interface + concrete driver (part TBD)
      actuators.{h,cpp}       # IActuators: stub until drivers arrive; encoder reading
      estop.{h,cpp}           # E-stop input, ISR sets an atomic flag
    control/
      control_task.{h,cpp}    # 100 Hz loop on core 1
      balance_algo/           # existing algorithm, wrapped by IBalanceAlgo
      disruption_gen.{h,cpp}
      safety_monitor.{h,cpp}
    calibration/
      calibration.{h,cpp}     # tare, 360° sweep, (homing hook)
    storage/
      config_store.{h,cpp}    # NVS read/write, schema version, defaults
      config_schema.h
    telemetry/
      sample.h                # packed 36 B struct
      ring_buffer.{h,cpp}     # static 3000-sample buffer, ACK-based freeing
      packet_codec.{h,cpp}    # header + samples + HMAC
    protocol/
      wire_format.h           # mirrors telemetry.py v1 + new CMD/EVENT frames
    net/
      wifi_mgr.{h,cpp}
      ble_prov.{h,cpp}        # wifi_prov_mgr wrapper + custom endpoint
      gateway_client.{h,cpp}  # TCP: NONCE/HELLO, STATE, CMD, BATCH/ACK, PING/PONG, EVENT
      udp_live.{h,cpp}
      ota.{h,cpp}
    web/
      debug_server.{h,cpp}    # AsyncWebServer + WebSocket
  data/                       # LittleFS: index.html.gz, app.js.gz
  test/                       # native (host) unit tests: codec, ring buffer, disruption gen, state machines
```

Keep hardware-free logic (codec, ring buffer, disruption generator, state machines) testable
with `pio test -e native`.

## 5. Tasks and timing

| Task | Core | Priority | Rate | Does |
|---|---|---|---|---|
| `control_task` | 1 | highest app priority | 100 Hz (`vTaskDelayUntil`) | read 4 load cells + IMU (+ encoders), safety check, op SM tick, disruption, balance step, actuator output, build sample, push to queue |
| `net_task` | 0 | medium | event-driven + 50 ms tick | conn SM, gateway client, pack 5 samples → UDP, append to ring buffer, BATCH timer, PONG |
| `web_task` / async server | 0 | low | 10–20 Hz push | debug WebSocket |
| Wi-Fi/BLE stacks | 0 | system | | |

- Core 1 → core 0 uses a FreeRTOS queue of 36 B samples, depth ≥ 20. The control task **never
  blocks** on the network: if the queue is full, drop the sample and set a flag.
- Commands go core 0 → core 1 through a queue as well.
- No `malloc`/`new` in the control loop. Allocate all big buffers at boot.
- NAU7802 maximum rate is 320 SPS. Run each cell at ≥ 100 SPS and, per tick, switch the mux and
  read the data-ready result. Don't wait for conversions inside the loop.

## 6. State machines

### Operation SM (core 1)

```
BOOT → SELF_TEST → IDLE → CALIBRATING → READY → PASSIVE ⇄ PAUSED
                                          └──→ ACTIVE  ⇄ PAUSED
PASSIVE/ACTIVE/PAUSED → READY (stop)
any → FAULT (E-stop, sensor fault, safety) → needs explicit CMD "clear_fault" → IDLE
IDLE → MAINTENANCE (motors disabled) → IDLE
IDLE → OTA_UPDATING → reboot
```
- Transitions come from CMD frames (section 7.6) and internal events (calibration done, fault).
- Actuators may move only in CALIBRATING, ACTIVE, and PASSIVE (only if passive actuation is
  enabled later). In every other state, outputs are zero.
- Every transition emits an EVENT (`state_changed`).

### Connectivity SM (core 0)

```
UNPROVISIONED → PROVISIONING(BLE) → WIFI_CONNECTING → REGISTERING(gateway HELLO) → ONLINE
ONLINE ⇄ OFFLINE (sampling continues into the ring buffer; on reconnect resend from last ACK)
```

## 7. Wire protocol (must match `telemetry-example-expertinteams/protocol/telemetry.py`)

Everything is **little-endian** and **packed**.

### 7.1 Message = header + samples + tag

```c
#pragma pack(push, 1)
typedef struct {            // 12 B, struct "<BBHII"
  uint8_t  version;         // 1
  uint8_t  msg_type;        // 1 = MSG_LIVE (UDP), 2 = MSG_BATCH (TCP)
  uint16_t count;           // samples that follow
  uint32_t device_id;       // numeric id from registration (provisioning)
  uint32_t boot_id;         // esp_random() at every boot
} wire_header_t;

typedef struct {            // 36 B, struct "<QI4f2hBBH"
  uint64_t t_us;            // board clock, µs since Unix epoch (set from server PING)
  uint32_t seq;             // +1 per sample, restarts at 0 each boot
  float    lc[4];           // FL, FR, BL, BR (unit: kg until mechatronics signs off)
  int16_t  roll;            // 0.01° steps
  int16_t  pitch;           // 0.01° steps
  uint8_t  actuator;        // actuator state code
  uint8_t  mode;            // 0 passive, 1 active, (OPEN: 2 calibrating)
  uint16_t flags;           // bit0 SENSOR_FAULT, bit1 CELL_SATURATED, extend together with server
} wire_sample_t;
#pragma pack(pop)
// tag: first 8 bytes of HMAC-SHA256(device_token, header || samples)  (use mbedTLS, hardware accelerated)
```
- UDP live packet = header + 5 samples + tag = 12 + 180 + 8 = **200 B**, sent every 50 ms.
- TCP BATCH = header (msg_type 2) + N samples + tag.
- The ring buffer stores samples **already packed**, so building a batch is memcpy.

### 7.2 TCP gateway framing (one persistent connection, port 9001 by default)

Every frame is `u32 length | u8 frame_type | payload`, where `length` = 1 + len(payload).

| # | Dir | Frame | Payload |
|---|---|---|---|
| 1 | S→B | NONCE | 16 random bytes, right after connect |
| 2 | B→S | HELLO | `device_id u32, boot_id u32, fw u16, flags u8` + `HMAC-SHA256(token, nonce ‖ those 11 bytes)` (32 B). flags bit0 = Wi-Fi power save on (must be 0) |
| 3 | S→B | STATE | `stream_on u8, batch_interval_ms u16, sample_rate_hz u16` |
| 4 | B→S | BATCH | one MSG_BATCH message |
| 5 | S→B | ACK | `boot_id u32, seq u32`: everything ≤ seq is stored, free it |
| 6 | S→B | PING | `t1 u64` (server µs) |
| 7 | B→S | PONG | `t1 u64, t2 u64 (board µs at receive), t3 u64 (board µs at send)` |
| 8 | S→B | **CMD** | **new, proposal**, see 7.6 |
| 9 | B→S | **EVENT** | **new, proposal**, see 7.6 |

- Server IDLE_TIMEOUT is 15 s. PING comes every 2 s after a burst of 5 at 100 ms, so PING
  traffic keeps the connection alive. If no frame arrives for 15 s, reconnect.
- Reconnect with exponential backoff (cap about 10 s). After HELLO, resend everything after
  `last_acked_seq` for the current boot.
- `stream_on = 0`: keep sampling and run control, but send no UDP and no BATCH. Samples
  outside a session get dropped on the server anyway.

### 7.3 UDP live

- Port 9000 by default. The server checks size, header, device, HMAC, that boot_id matches
  HELLO, and stale seq.
- **Required server change:** `realtime/udp.py` currently drops anything that isn't exactly
  `LIVE_PACKET_SIZE` (56 B = 1 sample). It must accept `count` 1..N and loop over the samples.
  Until that change lands, put a `build_config.h` constant `LIVE_SAMPLES_PER_PACKET`
  (default 5) and set it to 1 to stay compatible.

### 7.4 Clock

- On the **first PING** after boot, set `epoch_offset_us = t1 − esp_timer_get_time()`. After
  that, `board_now_us() = esp_timer_get_time() + epoch_offset_us`.
- Answer every PING with PONG(t1, t2, t3) and take t2/t3 as late and early as possible.
- Don't adjust the epoch again after the first PING. The server tracks the offset.
- Samples taken before the first PING: use `epoch_offset_us = 0` and set a flag bit
  (propose bit2 `CLOCK_UNSYNCED`).

### 7.5 Credentials

`device_id`, `device_token` (the HMAC key) and server host/ports come from provisioning
(section 9) and live in NVS. The token never goes over the network.

### 7.6 CMD / EVENT (new: proposal, agree with the server before relying on it)

Keep them simple and binary:
```
CMD   payload: cmd_id u32 | cmd u8 | args...
  cmd: 1 SET_MODE(mode u8: 0 passive, 1 active) | 2 START_CALIBRATION | 3 STOP | 4 PAUSE | 5 RESUME
       6 SET_DISRUPTION(profile struct, section 10) | 7 CLEAR_FAULT | 8 FORGET_WIFI
       9 START_OTA(url_len u16, url, sha256[32]) | 10 SET_CONFIG(key/value, optional)
EVENT payload: t_us u64 | seq_at u32 | event u8 | args...
  event: 1 STATE_CHANGED(from u8, to u8) | 2 CMD_RESULT(cmd_id u32, ok u8, reason u8)
         3 CALIBRATION_RESULT(ok u8, ...) | 4 FAULT(code u16) | 5 DISTURBANCE_START(id u32, offsets 4×i16 in 0.01 %BW, duration_ms u16)
         6 DISTURBANCE_END(id u32) | 7 OTA_PROGRESS(pct u8)
```
- Commands **run when they arrive**. Whichever source's command arrives first wins. A repeated
  `cmd_id` is ignored and acknowledged again.
- Every command is answered with `CMD_RESULT`. Reject a command that isn't valid in the
  current state, with a reason code.
- Keep EVENTs in a small separate queue (about 64 entries) and resend unacked ones after
  reconnect. Option: an `EVENT_ACK` frame, or rely on TCP plus resend after reconnect.
- The server needs `DISTURBANCE_START`/`END` for active-mode reaction metrics (SCRUM-157).

## 8. Telemetry buffer

- Static ring of 3000 × 36 B samples (30 s at 100 Hz).
- Every sample goes in the ring **and** into the current UDP packet.
- BATCH every `batch_interval_ms` sends all samples after `last_sent_seq`. ACK frees up to
  `seq`.
- On overflow, overwrite the oldest sample. The server detects the seq gap and records it in
  `Session.gaps`.
- **OPEN**: the user considered upload only at session end. Don't build that; continuous upload
  is the plan unless told otherwise.

## 9. Provisioning and BLE

- Use ESP-IDF `wifi_provisioning` (`wifi_prov_mgr_*`) with BLE transport and security 1
  (proof of possession), called directly. The Arduino `WiFiProv` wrapper doesn't expose
  custom endpoints.
- Add a **custom endpoint** (e.g. `"pivot-config"`) that receives
  `{device_id, device_token, server_host, udp_port, tcp_port}` and saves them to NVS.
- The mobile app (React Native) does the provisioning (SCRUM-170, SCRUM-171). It needs an
  ESP-provisioning library that supports custom endpoints.
- Wi-Fi status is reported back during provisioning (SCRUM-168).
- **BLE policy (approved):**
  - BLE is ON when:
    - the board has no credentials, or
    - Wi-Fi has failed for N minutes in a row (default 3), or
    - in the first M minutes after boot (default 5), **only while op state is IDLE**.
  - BLE is **never** on in CALIBRATING, READY, PASSIVE, ACTIVE or PAUSED. If one of these
    states is entered, stop BLE at once.
  - Stop it with `wifi_prov_mgr_stop_provisioning` / `deinit`, **without** permanently releasing
    BT controller memory. Use the plain event handler, not `FREE_BTDM`, so BLE can reopen
    without a reboot.
- **Reset to unconfigured (OPEN, proposed, there are no buttons):** support all three ways:
  1. CMD `FORGET_WIFI` from the server.
  2. BLE reopens on its own after N minutes of Wi-Fi failure.
  3. **Three power cycles within about 10 s each**: an NVS boot counter, cleared after 10 s of
     uptime.

## 10. Disruption generator (active mode)

- Generates a random offset for each of the 4 load-cell inputs (FL, FR, BL, BR) before they
  reach the balance algorithm. The algorithm itself is unchanged.
- **Offset unit: % of body weight.** Body weight = total load averaged over 2 s when ACTIVE
  starts (or taken from calibration). Offset in kg = pct / 100 × body_weight.
- Each disturbance:
  - Random per-cell offsets within `[-max_pct, +max_pct]`.
  - Random hold duration within `[min_ms, max_ms]`.
  - Random rest gap within `[rest_min_ms, rest_max_ms]` before the next one.
- **Ramp** (slew-rate limit, `ramp_ms`) going in and out. No step changes.
- **Clamp** the result so the commanded tilt stays within **±3°** (convert through the
  algorithm's expected tilt, or clamp in the actuator layer).
- **Pause** (offsets ramp to 0) when total load < `presence_threshold_kg`, or in FAULT or
  PAUSED.
- Seeded with `esp_random()`. The seed goes in an EVENT at session start so a session can be
  replayed.
- Emits `DISTURBANCE_START`/`END` EVENTs.
- Profile struct (from CMD `SET_DISRUPTION`, saved to NVS as the default):
  `max_pct, min_ms, max_ms, rest_min_ms, rest_max_ms, ramp_ms`. Make it easy to add a stronger
  "rodeo" profile later.
- Pure logic: give it a `tick(dt_ms, rng)` API and write host unit tests (bounds, ramp,
  clamp, pause).

## 11. Calibration

Runs on CMD `START_CALIBRATION`, only from IDLE or READY. Samples carry
`mode = calibrating` (OPEN: code 2) so the server leaves them out of progress reports.

1. **Tare** load cells with the board empty: average N samples per cell, save offsets.
2. **IMU level offset**: average roll/pitch at rest, save offsets.
3. **(DEFERRED) Actuator homing**: keep a `home()` hook in `IActuators` that does nothing for now.
4. **360° sweep**: drive the platform around the pivot at max tilt (±3°) for one full rotation.
   Record the IMU angles and load-cell response in each direction. Save the per-direction
   correction or scale factors.
   - OPEN: is a person standing on it or not?
   - Needs actuators, so it stays a stub until the drivers arrive. Write the sequencer now.
5. Pass/fail checks: all 4 cells respond, no saturation, IMU readings sane. Send
   `CALIBRATION_RESULT`. On pass, save to NVS and go to READY.

## 12. Config store (NVS namespace `pivot`)

`schema_ver`, `wifi` (handled by the prov manager), `device_id`, `device_token`,
`server_host`, `udp_port`, `tcp_port`, `lc_tare[4]`, `lc_scale[4]`, `imu_off_roll`,
`imu_off_pitch`, `sweep_cal` (blob), `disrupt_profile` (blob), `ble_boot_window_min`,
`wifi_fail_min`, `web_debug` (bool), `boot_counter` (power-cycle reset).

- Unencrypted.
- On a `schema_ver` mismatch, migrate or reset to defaults, but never wipe the credentials.

## 13. Open items

- **CONFLICT: phone commands.** The user wants commands from the server *or* the phone. BLE is
  only for Wi-Fi config and is off during sessions, so the recommended path is
  **phone → server → board** (the board only accepts commands over the gateway). Don't
  implement BLE commands.
- Balance algorithm signature and units: wrap it in `IBalanceAlgo { step(const Inputs&) → Outputs }`.
- IMU part number.
- CMD/EVENT layout and mode code 2: agree with whoever owns the server before release.
- Safety thresholds and fault policy (deferred). The skeleton should still check: E-stop,
  sensor timeout or NaN, cell saturation, |tilt| > limit, total load sanity, control loop
  overrun. Any of these → FAULT, actuators to zero.
- TLS later. The socket sits behind an interface.

## 14. Web debug page

- `ESPAsyncWebServer` + WebSocket on core 0. Enabled in the `debug` env or when the NVS flag
  `web_debug` is set.
- Push rate about 20 Hz, lowered to 5 Hz while streaming to the server.
- Assets are gzipped in LittleFS (`data/`). Use a plain `<canvas>`, **no chart libraries**
  (about 128 KB of filesystem).
- The page shows:
  - The 4 raw load cells, roll, pitch, op state, conn state, Wi-Fi RSSI, ring buffer fill,
    last ACK, UDP packets per second, loop timing.
  - A small **stability view** like the server's live talk page (`Server/web/static/web/js/polar-chart.js`):
    a top-down polar plot of CoP (x left/right, y back/front) with a trail of the last 40 points
    and the newest point larger, plus **sway area** (cm²) and **sway speed** (mm/s) over a
    rolling window.
- CoP is the only calculation done on the board:
  ```
  x = L·((FR+BR) − (FL+BL)) / total,  y = L·((FL+FR) − (BL+BR)) / total
  ```
  with L = half the cell span (placeholder 200 mm, same as `HALF_SPAN_MM` on the server). If
  the total is ≈ 0, nobody is on the board.

## 15. OTA

- Server-triggered: CMD `START_OTA(url, sha256)`, accepted **only in IDLE**.
- HTTP pull with `HTTPUpdate`/`Update`, verify the SHA-256, report `OTA_PROGRESS` EVENTs, reboot.
- Partition table `min_spiffs.csv` (2 × about 1.9 MB app slots + about 128 KB LittleFS).
- Mark the new image valid after it has connected to the gateway successfully (rollback
  otherwise).

## 16. Build order (milestones → Jira)

1. PlatformIO skeleton, tasks pinned to cores, config store, version (SCRUM-172).
2. Sample struct, packet codec + HMAC, ring buffer, with host unit tests against the Python
   encoder (SCRUM-165, SCRUM-163). Check: firmware bytes decode with `python -m protocol.decode`.
3. Wi-Fi + BLE provisioning with custom endpoint, BLE policy (SCRUM-167, SCRUM-168, SCRUM-169).
4. Gateway client: NONCE/HELLO, STATE, PING/PONG, BATCH/ACK, reconnect + resend
   (SCRUM-181, SCRUM-182, SCRUM-164).
5. UDP live sender (SCRUM-177) plus the `udp.py` multi-sample change on the server.
6. Load cells (mux + NAU7802) and IMU drivers, 100 Hz control task with a stub balance algorithm
   and stub actuators.
7. Operation state machine, command handler, CMD/EVENT frames.
8. Disruption generator, with unit tests.
9. Calibration sequencer (tare + IMU now; sweep and homing once actuators exist).
10. Web debug page, then OTA.

**End-to-end test:** run the telemetry-example stack (`docker compose up`, `python -m realtime`,
Django `demo_setup` → device 1, token `demo-token-1`). Point the board at it, start a session in
the web UI, and check the live polar view updates and the stored record has no gaps after a
Wi-Fi drop.

## 17. Coding rules

- C++17, no exceptions, no RTTI.
- No dynamic allocation after `setup()` in control code. MISRA-minded (the report lists MISRA C/C++).
- One responsibility per file. Hardware behind interfaces so logic can be unit tested on the host.
- All tunables in `build_config.h` or NVS. No magic numbers in the code.
- Log through one macro with levels. Never log the token.
