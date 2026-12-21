# Control loop (`src/bench/bench_io.cpp`)

The same control core runs in `env:release` and `env:bench`. Everything is at one rate,
**100 Hz** (`BENCH_RATE_HZ`, 10 ms). `CONTROL_RATE_HZ` (200) and `AHRS_SETTLE_TICKS` in
`build_config.h` are leftovers. They're only used in a `static_assert`.

## Two tasks on core 1

```mermaid
flowchart LR
    subgraph S["bench_i2c (prio 19), every 10 ms"]
        S1["IMU read<br/>(BNO08x accel + gyro)"] --> S2["4 load cells<br/>(320 SPS: new value each pass)"] --> S3["publish SensorFrame"]
    end
    subgraph C["bench_io (prio 20), every 10 ms"]
        C1["newest SensorFrame"] --> C2["AHRS step"] --> C3["session:<br/>self-test, safety, op state"] --> C4["homing / jog / Follow /<br/>session → ADRC"] --> C5["actuator writes"] --> C6["28 B telemetry sample"] --> C7["page status"]
    end
    S3 --> C1
```

- **Sensor task** (`sensorTask`): the only user of the I²C bus. The IMU read stops once a new
  accel *and* gyro report are in. It drains the whole queue only when it was called late. A load
  cell that stops converting for 1 s is re-initialised on its own, one cell at a time, each at most every 2 s. The IMU is
  re-initialised after 1 s without data. Automatic re-init only happens while nothing moves
  (`g_allow_autoinit`).
- **Control task** (`taskMain`): never touches I²C. A late tick re-anchors the schedule and counts
  as an overrun (10 in a row = `LOOP_OVERRUN` fault).

## Attitude (AHRS)

`AttitudeEstimator` wraps the generated Kalman AHRS (`lib/control/pivot_ahrs_ert_rtw`, MATLAB
`ahrsfilter`, generated for 5 ms). `setPeriod(0.01)` overwrites its sensor and Kalman period
fields before and after each step, so it integrates for 10 ms.

- Stepped every tick with the newest IMU sample, as long as that sample is at most 50 ms old.
- Its angle is used only after 100 ticks (1 s) of settling. After an IMU gap of more than 1 s the
  filter restarts and settles again.
- Magnetometer: `IMU_USE_MAG 0` (default) feeds a synthetic field computed from the accelerometer,
  so roll and pitch can't be pulled by motor fields. Yaw only drifts.
- `roll`, `pitch` = AHRS angle − the saved level offsets (`imu_off`, page "Set level here").

Axis conventions (as mounted, `build_config.h`): IMU pitch + = **left** side down,
roll + = **back** down. On the wire this becomes roll + = right side down, pitch + = front down
(`wireTilt`).

## Who drives the actuators

Every tick exactly one of these writes both channels, which also feeds the driver watchdog:

| Priority | Source | Needs |
|---|---|---|
| 1 | Homing sequence | IMU |
| 2 | Page jog: actuator 1/2 (raw), roll/pitch (mapped), Follow load | jog keep-alive within 300 ms; mapped jog and Follow need homed |
| 3 | Session drive (PASSIVE / ACTIVE) | homed, AHRS angle; PASSIVE also the load cells |
| 4 | Nothing: 0 V | |

### Homing (`homingTick`)

Starts from a platform levelled by hand. Steps:

1. **Settle** 1 s, then tare the load cells and zero the encoders. The IMU level is *not* changed.
2. **Sweeps**: drive one axis open loop at the speed until the AHRS reads the target tilt. The
   encoder count there becomes that side's limit. Opposite side, then back to the centre with the
   encoder position loop (`posCmdAt`), then the other axis.
3. **Final centre**: both axes to count 0 → homed. The driver then refuses moves past the limits.

| Variant | Started by | Tilts |
|---|---|---|
| Custom (`kSweepsCustom`) | page "Home (4 / 2 / 4 / 3.5°)", server CALIBRATE (speed 60 %) | `HOMING_CUSTOM_DEG`: actuator 1 + 4°, 1 − 2°, 2 − 4°, 2 + 3.5° |
| Symmetric (`kSweeps`) | page "Home ± max tilt" | ± the page's max tilt (default 3°, at most 10°) |

It aborts on: IMU lost for 100 ms, actuator fault, wrong direction, the encoder not counting,
a 15 s move timeout, or STOP. The per-side tilts reached become the caps for Follow and the
session (`g_home.cap`). Homing is lost on reboot.

### Follow load and the session target (`followTargets`)

1. Per cell: `kg = max(0, (raw − tare) / scale)` from a fast EMA of the raw counts (α 0.3).
2. Someone is on from 4 kg total, off below 2 kg held for 300 ms.
3. ACTIVE only: each cell gets `+ offset × body weight` (offsets from the disturbance).
4. CoP: `x = 200·((FR+BR) − (FL+BL)) / total` (+ right), `y = 200·((FL+FR) − (BL+BR)) / total` (+ front).
5. Target tilt **toward** the CoP: right-side-down = `gain·x`, back-down = `−gain·y`, clamped to the
   homed max tilt. `gain` = the page's Follow gain (default 0.02 °/mm, 0..0.2). Nobody on = level.
6. `followAxisSp` maps that to the IMU axes (`ACT_ROLL_CHANNEL`, `ACT_*_DIR`, `FOLLOW_CH_SIGN`) and
   clamps each side to its homed cap.

PASSIVE uses the measured loads. ACTIVE uses the disturbed loads, so the person has to lean
against the offsets to keep the board level.

### ADRC with a hold zone

`AdrcBalanceAlgo` wraps the generated first-order ADRC (`lib/control/pivot_adrc_ert_rtw`). The
generated code is a singleton, so each axis swaps its own state in and out around each step. It runs
when Follow load or the session drives. Each axis has setpoint `r` = target angle and measurement
`y` = AHRS angle, in rad:

```
u  = clamp(((r − x1)·ωc − x2) / b0, ±1)
x1 += (b0·u + x2 + 2ωo·(y − x1))·Ts
x2 += ωo²·(y − x1)·Ts
```

`ADRC_B0` 20, `ADRC_WC` 8, `ADRC_WO` 40, `Ts` 0.01 s, the same on both axes. The setpoint is also
clamped to ±`MAX_TILT_DEG` (3°) inside `AdrcBalanceAlgo`.

- **Reset** (x1 = measured angle, x2 = 0) when it starts, so there is no kick.
- **Hold zone**: when both axes are within 0.3° of the target, the output is 0 and the observer
  resets. It only drives again once an axis is more than 0.6° off. The actuators don't move below
  about 12 V, so without the zone the observer would wind up and the platform would hunt.
- **Speed cap** after the ADRC: |u| ≤ the page's speed slider (Follow), or
  `SESSION_UMAX_BY_LEVEL[difficulty]` (session: 60 % at level 0–1, up to 100 % at 5).

`b0` should be the real tilt rate at full command (rad/s). 20 is far above what the actuators
can do, so the loop acts like a slow integrator.

## Actuator driver (`src/hal/actuators.cpp`)

`u ∈ [−1, 1]` → `V = u × ACT_VOLT_CAP` (24 V) → PWM duty `V / ACT_SUPPLY_V` (20 kHz, 10 bit) on
the DFR0601 (INA / INB give the direction, both low = brake).

- Encoders: PCNT, x4 quadrature, glitch filter 10 µs. Once homed, every drive is checked against
  the limits: a move further out is refused, a move back inwards is allowed.
- Reversal: coast 50 ms before driving the other way.
- Stall: above 6 V with no count for 500 ms → actuator fault (can be turned off from the page).
- Watchdog (esp_timer): no command for 100 ms → coast.
- `ActuatorOutput` (slew limit `ACTUATOR_MAX_SLEW_PER_S`) and `IActuators::home()` (end-stop
  homing) exist but the control core doesn't use them.

## Session: op state and safety

```mermaid
stateDiagram-v2
    [*] --> BOOT
    BOOT --> SELF_TEST
    SELF_TEST --> IDLE : AHRS angle + all 4 cells up
    SELF_TEST --> FAULT : not within 8 s (SELF_TEST_FAILED)
    IDLE --> CALIBRATING : homing runs
    IDLE --> PASSIVE : stream_on, mode passive
    IDLE --> ACTIVE : stream_on, mode active
    note right of IDLE
        After self-test the state is derived every tick:
        fault latched → FAULT, homing → CALIBRATING,
        stream_on → PASSIVE / ACTIVE, else IDLE
    end note
```

`stream_on`, mode and difficulty come from the server's STATE, unless the page overrides them
(Session: Server / Off / Passive / Active + level). The page's jog, Follow and Home always take
priority over the session.

**Safety monitor** (`src/control/safety_monitor.cpp`), checked every tick after self-test. The
first match is latched:

| Order | Check | Fault |
|---|---|---|
| 1 | E-stop pin (none configured) | ESTOP (1) |
| 2 | actuator driver fault | ACTUATOR_FAULT (10) |
| 3 | no settled AHRS angle for 1.5 s | IMU_TIMEOUT (9) |
| 4 | roll / pitch NaN | SENSOR_NAN (3) |
| 5 | \|tilt\| > 6° (skipped while homing) | TILT_LIMIT (5) |
| 6 | once the cells were up: not all fresh for 500 ms, NaN, saturated | LOAD_CELL_TIMEOUT (2), SENSOR_NAN, CELL_SATURATED (4) |
| 7 | PASSIVE / ACTIVE only: total load outside −10…250 kg | LOAD_SANITY (6) |
| 8 | 10 overruns in a row | LOOP_OVERRUN (7) |

A latched fault sends a FAULT event and stops the session drive. CLEAR_FAULT (server) or
Clear fault (page) clears the E-stop latch and actuator faults, then the session fault. It's
refused while another fault is still present.

## Disturbance (`src/control/disturbance.cpp`, ACTIVE only)

One cell at a time: a random cell (never the same twice in a row) gets a positive offset of
50–100 % of `kDifficultyMaxBw[level]` (0, 8, 16, 24, 32, 40 % of body weight). It eases in with
a smoothstep over 1.0 s (level 1) to 0.5 s (level 5). Ramp + hold last 3–8 s, then the next cell
takes over. Outside ACTIVE the offsets ease back to 0. The vector sent on the wire is
`x = 200·((oFR+oBR) − (oFL+oBL))`, `y = 200·((oFL+oFR) − (oBL+oBR))` in mm.

## Telemetry sample

One 28 B sample per tick: CoP of the measured loads, wire tilt, disturbance vector, op state,
difficulty, flags (sensor fault, cell saturated, clock unsynced, queue dropped, disturbance,
calibrating). It goes to the network task's sample queue (release). Path from there:
[telemetry_buffering.md](telemetry_buffering.md).
