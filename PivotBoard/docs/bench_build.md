# Bench build (`env:bench`) and the page

`env:bench` is the release firmware without the game server: the same control core
(`src/bench/bench_io.cpp`), drivers and page, plus Wi-Fi / BLE provisioning. The session still runs,
but only the page can start PASSIVE / ACTIVE.

Nothing moves unless the page asks for it: a jog or Follow load stops 300 ms after the page's last
keep-alive (`ACT_JOG_DEADMAN_MS`), a session drive needs a homed platform, and the driver watchdog
coasts after 100 ms without a command.

Wiring: [hardware_bringup.md](hardware_bringup.md), section 1.

## Flash

```bash
pio run -e bench -t upload
pio run -e bench -t uploadfs     # the page; run python tools/gzip_web.py first after editing web_src/bench.html
```

Without the filesystem image the board serves a short "page missing" notice. Bench and release
share `data/`, so switching builds only needs **Upload**.

Wi-Fi: with no credentials, BLE opens as `PIVOT_xxxxxx` for the app (the server fields are ignored).
If Wi-Fi keeps failing for 3 min, it reboots into BLE. The three-power-cycle reset is **off** in this
build, because every flash or serial-monitor open counts as a power-on. The page starts once BLE is off.

## The page (`http://pivot.local`, `web_src/bench.html`)

| Card | What it does |
|---|---|
| **Session** | op state, latched fault (**Clear fault**), why the session is or isn't driving, target / wire tilt, disturbance, sample counters. **Server / Off / Passive / Active** + level 1–5. Release only: **Game server** link state, **Use TLS / Use plain TCP**, STATE, clock, buffer, last error |
| **Actuators** | voltage slider (% of `ACT_VOLT_CAP`), hold **− / +** per physical actuator (keys 1/Q, 2/W, Esc = STOP), counts, mm and volts. **Home (4 / 2 / 4 / 3.5°)**, **Home ± max tilt**, **Clear fault**, **Follow load** with its gain, **Stall detection** on / off |
| **Identify actuators** | **Test actuator N** drives "+" for 1 s, measures the encoder and IMU change and drives back. After both it prints the mapping lines for `build_config.h`. **Tilt by axis** jogs roll / pitch through the mapping (needs homed) |
| **IMU** | AHRS roll / pitch (and accelerometer-only tilt), gravity vector, gyro, raw mag, read stats. **Set level here** saves the level offsets to NVS |
| **Load cells** | raw, filtered, tare, counts/kg, kg, reads/s per cell, a platform view with the CoP, total. **Tare** (empty), known weight → **scale all** or per cell. **Save to board** writes tare and scale to NVS |
| **Graphs** | last 10 s at 50 Hz: tilt, load cells + total, actuator positions, volts |
| **I2C bus** | **Scan** (expected `bus: 70`, `ch0..3: 2A`, `ch4: 4A`), **Re-initialise sensors** |

JSON API (`src/bench/bench_web.cpp`):

| Request | |
|---|---|
| `GET /api/b?s=<seq>` | status + graph samples newer than `seq` |
| `POST /api/jog` `t=0..4 v=-1..1 [p=press id] [g=deg/mm]` | t = actuator 1, actuator 2, roll, pitch, Follow load. Repeat within 300 ms. `g` alone sets the Follow gain |
| `POST /api/cmd` `c=<name>` | `stop home home_custom zero clear tare scale_cell scale_total level save scan reinit stall`, plus `cell=`, `kg=` where needed; `c=session m=server\|off\|passive\|active l=1..5`; release: `c=secure on=0\|1` |

There is no authentication: anyone on the same network can move the platform.

## Suggested order

1. **Actuator power off.** **Scan**: every device should be listed.
2. **IMU:** tilt by hand and check the signs ([hardware_bringup.md](hardware_bringup.md) step 3).
   On a level platform press **Set level here**.
3. **Load cells:** press each corner and check it matches FL / FR / BL / BR, otherwise fix
   `LOAD_CELL_MUX_CHANNEL`. **Tare**, known weight, **scale all**, **Save to board**.
4. **Actuator power on, 20–30 %.** Tap **+** on each actuator: the counts must go up. Run
   **Test actuator 1 / 2** and paste the printed lines into `build_config.h`.
5. **Level the platform** with the actuator buttons, press **Home** and keep clear. It ends with
   "homed" and the limits.
6. **Tilt by axis** to check the mapping, then **Follow load**: pressing a side must lower that side
   (`FOLLOW_CH_SIGN`).

## Homing and Follow load

Both are explained in [control_loop.md](control_loop.md). In short:

- **Home** tares the load cells, zeroes the encoders and tilts each side to its target, recording
  the limits. Until homed, only the raw actuator buttons move. Homing is lost on reboot.
- **Follow load** tilts the platform toward the person's CoP (gain × CoP, default 0.02 °/mm, at most
  the homed tilt per side), held by the ADRC with the slider as the speed cap. It holds still while
  the IMU or a load cell is out, and stops with the button, STOP, Esc, leaving the tab or a missed
  keep-alive.

## Timing

Two tasks on core 1, both at 100 Hz: `bench_i2c` (prio 19) reads the IMU and all four cells,
`bench_io` (prio 20) runs the AHRS, homing / jog / Follow / session and writes the actuators. The
page shows the loop rate, work time, sensor-task rate, IMU gaps and BNO08x resets.
