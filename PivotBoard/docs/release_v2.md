# Release build = bench control core + wire v2

Since firmware 0.2.0 (`FW_VERSION` 0x0200) the release build is the bench build's control code
plus the game-server link:

| Part | Code | Notes |
|---|---|---|
| Sensors, homing, Follow load, ADRC, AHRS | `src/bench/bench_io.cpp` | identical in `env:bench` and `env:release` |
| Session: op state, safety monitor, server CMDs, ACTIVE disturbance, 100 Hz wire samples | `bench_io.cpp`, section "session" | runs in the control task; the bench build runs it too (no server: IDLE unless the page picks Passive / Active) |
| Disturbance | `src/control/disturbance.*` | exact port of the simulator's |
| Server link | `src/net/` (gateway_client, udp_live, transport, net_task) | wire v2, TLS or plain — [protocol.md](protocol.md) |
| Web page | `web_src/bench.html` → `data/bench.html.gz` | the bench page + a Session / Game server panel |

Removed (superseded by the above): the old 200 Hz `control_task`, `op_state_machine`,
`calibration/`, `disruption_gen`, `event_buffer`, the old debug/OTA pages and web OTA,
`web_src/index.html`, `app.js`, `sim.html`.

## Flashing

```
pio run -e release -t upload
pio run -e release -t uploadfs      # the page
```

If the board ran other firmware (e.g. Simulink) that changed the partition table, flash
bootloader + partitions + boot_app0 + firmware + LittleFS together.

## Page

- **Session** panel: op state, latched fault (Clear fault), why the session is / is not driving,
  target tilt, wire tilt, disturbance, sample counters. **Server / Off / Passive / Active** + level
  override the server's STATE (Server = follow STATE).
- **Game server**: link state, TLS / plain switch, STATE, clock, buffer, traffic, last error.
- Everything else is the bench page; its controls work at any time and take priority.
