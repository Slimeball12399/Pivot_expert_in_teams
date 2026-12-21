# Build, flash, test

## Environments (`platformio.ini`)

| Env | Purpose | Notable flags |
|---|---|---|
| `release` (default) | the real board: control core, game-server link, web page | `PIVOT_WEB_DEBUG_FORCED=1`, `PIVOT_LOG_LEVEL=3` (info) |
| `web` | same as `release` (kept for old scripts) | |
| `debug` | `release` with debug logging | `PIVOT_LOG_LEVEL=4`, `build_type = debug` |
| `sim` | `release` with a simulated platform, see [simulator.md](simulator.md). Never on a real board | `PIVOT_SIM=1` |
| `bench` | control core + page + provisioning, no game server, see [bench_build.md](bench_build.md) | `PIVOT_BENCH=1` |
| `native` | host unit tests | `PIVOT_NATIVE=1`, only the pure-logic sources, `lib/control` ignored |

Shared ESP32 settings: board `esp32dev`, Arduino-ESP32 v3 (IDF 5.5), `-std=gnu++17`, partitions
`huge_app.csv` (one 3 MB app slot, no OTA), LittleFS, `-Wl,--wrap=shtp_close` (see `src/hal/imu.cpp`),
AsyncTCP stack 8 KB, `tools/patch_asynctcp.py` as a pre-script. Our own sources also get
`-Wall -Wextra -fno-exceptions -fno-rtti`. Libraries: ArduinoJson 7, ESPAsyncWebServer + AsyncTCP,
Adafruit BNO08x, ICM20X, BusIO, Unified Sensor.

```bash
pio run -e release -t upload          # build + flash
python tools/gzip_web.py              # web_src/ -> data/*.gz
pio run -e release -t uploadfs        # the page (LittleFS)
pio device monitor                    # 115200 baud, exception decoder
pio test -e native                    # host tests (needs gcc/g++ on PATH)
```

If the board last ran the Simulink firmware, flash the bootloader, partition table and `boot_app0`
too (a plain `upload` does that), because Simulink uses a different partition table.

## Boot (`src/main.cpp`)

```mermaid
sequenceDiagram
    participant M as setup()
    participant CT as bench_io (core 1)
    participant NT as net task (core 0)
    M->>M: config_store::load(); power-on counter (release only, >= 3 -> forget Wi-Fi)
    M->>M: boot_id = esp_random(), ipc::init()
    M->>CT: bench_io::start(): sensor task + control task
    M->>NT: net_task::start(boot_id, forget)
    CT->>CT: self-test (8 s: AHRS + all 4 cells) -> IDLE / FAULT
    NT->>NT: wifi_mgr::begin, BLE if policy wants it
    NT->>NT: once BLE is off: ring + sample queue, GatewayClient, web server
    NT->>NT: 10 ms loop: Wi-Fi, BLE policy, gateway, samples, events, conn SM
```

The bench build calls `bench::start()` instead: the same control core, plus `bench_net` for Wi-Fi,
BLE and the web server.

## Unit tests (`test/`)

| Suite | Covers |
|---|---|
| `test_codec` | sample, LIVE, HELLO and STATUS byte-identical to `wire_v2.py`, struct = serialised bytes, round-half-even + clamp, multi-sample verify + tamper, streaming encoder = one-shot, frame parser (split, back-to-back, oversize, zero length) |
| `test_ring_buffer` | peek across blocks, overflow overwrites the oldest, ACK with gaps, event layout |
| `test_disturbance` | timing per level, one positive cell at a time, offsets within the level, easing back to 0, vector formula |
| `test_state_machines` | conn SM, BLE policy, command dedupe (incl. the last 64 ids), safety priorities |

On the host, `src/crypto/hmac_sha256_portable.cpp` stands in for mbedTLS. The tests can't run on
the development PC (no host gcc). Run `pio test -e native` on a machine or CI that has one.

## Where to change things

| To change | Edit |
|---|---|
| Rates, buffer sizes, ports, timeouts, ADRC tuning, homing tilts, load-cell mapping, safety placeholders | `include/build_config.h` |
| GPIOs | `include/pins.h` |
| Firmware version in HELLO / STATUS | `include/version.h` |
| Control behaviour (homing, Follow, session) | `src/bench/bench_io.cpp` |
| Disturbance | `src/control/disturbance.cpp`, levels in `wire::kDifficultyMaxBw` |
| Page | `web_src/bench.html`, then `python tools/gzip_web.py` and `uploadfs` |
| Wire format | `src/protocol/wire_format.h` and `src/telemetry/packet_codec.*` (keep them byte-equal to `wire_v2.py`) |
