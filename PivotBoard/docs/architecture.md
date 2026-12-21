# Architecture

## System context

```mermaid
flowchart TB
    User(("Speaker on<br/>the board"))
    subgraph PIVOT["PIVOT board"]
        LC["4 load cells<br/>FL FR BL BR"]
        ADC["4 × NAU7802 (24-bit ADC)"]
        MUX["TCA9548A I²C mux (0x70)"]
        IMU["BNO08x IMU<br/>(mux channel 4)"]
        ESP["ESP32-WROOM-32<br/>this firmware"]
        DRV["DFRobot DFR0601<br/>dual H-bridge"]
        ACT["2 × linear actuators<br/>+ Hall encoders"]
        LC --> ADC --> MUX -- I²C --> ESP
        IMU --> MUX
        ESP -- PWM / INA / INB --> DRV --> ACT
        ACT -- encoders --> ESP
    end
    User -- stands on --> LC
    ESP <-->|"TCP 9001 (TLS or plain) + UDP 9000"| RT["game server<br/>(realtime gateway)"]
    App["Mobile app"] -. "BLE (provisioning only)" .-> ESP
    Browser["Browser"] -- "http://pivot.local" --> ESP
```

The board measures, controls the platform tilt and streams telemetry. Scores and session storage
live on the server. The E-stop is a switch in the 24 V actuator supply; the firmware does not read
it (`pins::kEstop = -1`).

## Builds

| Env | What runs |
|---|---|
| `release` (default), `web`, `debug` | control core (`src/bench/bench_io.cpp`) + web page + game-server link (`src/net/`) |
| `bench` | control core + web page, Wi-Fi/BLE provisioning only, no game server |
| `sim` | `release` with the sensors and actuators replaced by a model (`src/sim/`) |
| `native` | host unit tests of the pure-logic modules |

Release and bench share the same control core; the bench build just has no network task.

## Cores and tasks

```mermaid
flowchart LR
    subgraph Core1["Core 1"]
        IO["bench_io<br/>prio 20 · 100 Hz<br/>control, session, telemetry"]
        I2C["bench_i2c<br/>prio 19 · 100 Hz<br/>owns the I²C bus"]
    end
    subgraph Core0["Core 0"]
        NT["net_task<br/>prio 10 · 10 ms<br/>(release only)"]
        WEB["AsyncWebServer / AsyncTCP"]
        SYS["Wi-Fi, BLE, esp_timer"]
    end
    I2C -- "SensorFrame (spinlock)" --> IO
    IO -- "sample queue (200 × 28 B)" --> NT
    IO -- "event queue (16)" --> NT
    NT -- "command queue (8)" --> IO
    NT -- "atomics: stream_on, mode, difficulty" --> IO
    IO -- "status + graph ring (mutex)" --> WEB
    WEB -- "jog / cmd queue" --> IO
```

| Task | Core | Prio | Period | Does |
|---|---|---|---|---|
| `bench_i2c` | 1 | 19 | 10 ms | IMU read, all four load cells, sensor re-init, I²C scan |
| `bench_io` | 1 | 20 | 10 ms | AHRS, homing, jog, Follow load, session (op state, safety, disturbance), ADRC, actuator writes, telemetry samples, page status |
| `net_task` | 0 | 10 | 10 ms | Wi-Fi, BLE provisioning policy, SNTP, gateway client, ring buffer, UDP LIVE, events; starts the web server |
| actuator watchdog | esp_timer | – | – | coasts both actuators if no command for `ACT_WATCHDOG_MS` |

In the bench build `bench_net` (core 0) does Wi-Fi + BLE and then starts the web server.

Rules the code keeps:

- **The control task never blocks on I²C or the network.** The sensor task publishes the newest
  values; queue posts use timeout 0. A full sample queue drops the sample and flags the next one
  `QUEUE_DROPPED`.
- **BLE and the big heap users never coexist.** The sample queue, the outage ring and the web server
  are allocated only after BLE provisioning has released its memory.
- **One writer per shared value**: atomics for the session settings and op state, short critical
  sections for the sensor frame and page status.

## Module map

| Path | Responsibility |
|---|---|
| `src/main.cpp` | Config load, power-cycle reset counter, starts the control core and (release) the network task |
| `include/build_config.h` | Compile-time tunables |
| `include/pins.h` | GPIO map |
| `include/version.h` | `FW_VERSION` (0x0200), sent in HELLO and STATUS |
| `src/bench/bench_io.cpp` | The control core: sensor task, control task, homing, Follow load, session, page JSON |
| `src/bench/bench_web.cpp` | Web server: page + JSON API |
| `src/bench/bench_net.cpp` | Bench build only: Wi-Fi + BLE, then the web server |
| `src/control/` | AHRS wrapper, ADRC wrapper (`balance_algo/`), disturbance, safety monitor, CoP |
| `src/hal/` | Load cells (NAU7802 via mux), IMU drivers (BNO08x / ICM-20948 / MMA8451), actuator driver, E-stop |
| `src/net/` | Network task, Wi-Fi, BLE provisioning, gateway client, UDP LIVE, transport (TCP / TLS), clock |
| `src/app/` | Op / fault enums, conn state machine + BLE policy, command dedupe, event builders, inter-core queues |
| `src/protocol/` | Wire v2 structs and constants, frame parser |
| `src/telemetry/` | Sample helpers, packet codec, outage ring buffer |
| `src/crypto/` | HMAC-SHA256 (mbedTLS / portable), AES-256-GCM (mbedTLS) |
| `src/storage/` | NVS schema and store |
| `src/sim/` | Platform model for `env:sim` |
| `lib/control/` | MATLAB-generated AHRS and ADRC (unmodified) |
| `web_src/bench.html` → `data/bench.html.gz` | The page, gzipped by `tools/gzip_web.py` |
| `test/` | Unity host tests |
