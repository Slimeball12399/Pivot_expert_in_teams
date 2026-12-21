# PIVOT board firmware: documentation

ESP32 firmware for the PIVOT actuated balance board. It reads four load cells and an IMU, tilts
the platform toward the person's centre of pressure (with a disturbance added in active mode), and
streams telemetry to the game server.

The diagrams are [Mermaid](https://mermaid.js.org/). They render on GitHub, and in VS Code with the
"Markdown Preview Mermaid Support" extension.

| Document | Covers |
|---|---|
| [architecture.md](architecture.md) | Builds, cores and tasks, data flow, module layers, source map |
| [control_loop.md](control_loop.md) | The 100 Hz control core: sensor task, AHRS, homing, Follow load, session, ADRC, safety, actuator output |
| [state_machines.md](state_machines.md) | Op state, connectivity SM, BLE policy, homing sequence |
| [release_v2.md](release_v2.md) | What the release build is made of |
| [protocol.md](protocol.md) | Wire format v2: TLS / plain, UDP LIVE (AES-GCM / HMAC), STATE, BATCH/ACK, PING/PONG, CMD/EVENT, STATUS |
| [telemetry_buffering.md](telemetry_buffering.md) | Sample path, ring buffer, outage and resend, events |
| [provisioning_config_ota.md](provisioning_config_ota.md) | BLE provisioning, the `pivot-config` endpoint, NVS keys, reset, OTA (off) |
| [hardware.md](hardware.md) | Wiring, pins, NAU7802, IMU and actuator drivers |
| [hardware_bringup.md](hardware_bringup.md) | **Real board**: wiring diagram, IMU check, actuator identification, homing, tuning, magnetometer |
| [bench_build.md](bench_build.md) | `env:bench` and the page at pivot.local |
| [simulator.md](simulator.md) | `env:sim`: the simulated platform behind the HAL |
| [build_and_test.md](build_and_test.md) | PlatformIO envs, flashing, boot, host unit tests, where to change things |

Related files:

- [`include/PIVOT_FIRMWARE_SPEC.md`](../include/PIVOT_FIRMWARE_SPEC.md): the original spec
- [`FIRMWARE_NOTES.md`](../FIRMWARE_NOTES.md): where the code departs from the spec, and the open items

## One-minute tour

```mermaid
flowchart LR
    subgraph Board["ESP32 (this firmware)"]
        direction TB
        C1["Core 1<br/>bench_i2c + bench_io<br/>100 Hz sensors, control, samples"]
        C0["Core 0<br/>net task<br/>Wi-Fi, BLE, TCP/TLS, UDP, web page"]
        C1 -- "samples + events" --> C0
        C0 -- "commands" --> C1
    end
    Sensors["4 load cells<br/>IMU"] --> C1
    C1 --> Act["2 linear actuators"]
    C0 <-->|"TCP / TLS<br/>HELLO, STATE, BATCH/ACK, PING/PONG, CMD/EVENT"| Server["game server"]
    C0 -- "UDP LIVE" --> Server
    Phone["Mobile app"] -. "BLE provisioning only" .-> C0
    Browser["Browser"] <-->|"http://pivot.local"| C0
```
