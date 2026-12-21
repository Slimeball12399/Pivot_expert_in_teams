# Hardware bring-up: IMU, actuators, axis mapping, tuning

How to wire, configure, test and tune the real board. Every constant named here is in
`include/build_config.h` unless a file is given. Both `env:bench` and `env:release` have the same
page and control core ([bench_build.md](bench_build.md)); the bench build just has no game server.
Flash the firmware, then **Upload Filesystem Image** once, and again after any change in
`web_src` (`python tools/gzip_web.py` first). The page is at `http://pivot.local`.

## 1. Connections

As wired on the board. Based on the team's KiCad sheet (`Pivot_expert_in_teams/Electrical files/Wiring diagram`);
the DFR0601 channels are swapped relative to the sheet, other deviations are marked **(!)**. Pins live in `include/pins.h` only.

```
                       ESP32-DEV 38-pin (ESP32-WROOM-32)
                  ┌─────────────────────────────────────────────┐
  I2C ────────────┤ GPIO21 SDA ─┐                               │
                  │ GPIO22 SCL ─┴─ Qwiic TCA9548A mux (0x70)     │
                  │                  ch0 ─ NAU7802 (0x2A) ─ LC FL │
                  │                  ch1 ─ NAU7802 (0x2A) ─ LC FR │
                  │                  ch2 ─ NAU7802 (0x2A) ─ LC BL │
                  │                  ch3 ─ NAU7802 (0x2A) ─ LC BR │
                  │                  ch4 ─ BNO08x (0x4A) (!)      │  IMU_MUX_CHANNEL = 4
                  │ 3V3 ── mux 3V3 (Qwiic powers the boards behind it)
                  │                                              │
  DFR0601 ch1 ────┤ GPIO26 ── PWM1                ACTUATOR 1 (M1)│
                  │ GPIO5  ── INA1                               │
                  │ GPIO4  ── INB1   (!) GPIO4 must not also be on GND (sheet draws it there)
  M1 encoder ─────┤ GPIO34 ── ENC_A  input-only: EXTERNAL pull-up│
                  │ GPIO35 ── ENC_B  input-only: EXTERNAL pull-up│
                  │                                              │
  DFR0601 ch2 ────┤ GPIO25 ── PWM2                ACTUATOR 2 (M2)│
                  │ GPIO18 ── INA2                               │
                  │ GPIO19 ── INB2                               │
  M2 encoder ─────┤ GPIO32 ── ENC_A  internal pull-up            │
                  │ GPIO33 ── ENC_B  internal pull-up            │
                  │ GND ── DFR0601 GND, encoder ENC-, mux GND, PSU grounds (common!)
                  │ 5V/VIN ── 5 V PSU (!) not drawn on the sheet: the ESP32 needs a supply
                  └─────────────────────────────────────────────┘

  HRP-300-24 (24 V)  +V ──[ E-stop, NC ]── DFR0601 P+      -V ── DFR0601 P-  (and common GND (!))
  DFR0601 M1_A/M1_B ── actuator 1 MOTOR+/MOTOR-      M2_A/M2_B ── actuator 2 MOTOR+/MOTOR-
  Encoders: ENC+ from DFR0601 VCC, ENC- to GND
```

Things the KiCad sheet gets wrong or leaves open, and what the firmware assumes:

- **(!) DFR0601 pins differ from the sheet:** PWM1 26, INA1 5, INB1 4; PWM2 25, INA2 18,
  INB2 19; M1 encoder 34/35, M2 encoder 32/33. The sheet ties GPIO4 to GND: that wire must
  go, GPIO4 driven high while on GND is a short.
- **(!) The IMU is a BNO08x** (BNO080/085/086), not the MMA8451 drawn on the sheet (which
  is also not connected there). The firmware expects it on mux channel 4 at 0x4A
  (`IMU_MUX_CHANNEL`, `IMU_I2C_ADDR`; 0x4B with the ADR pin high), on its own channel;
  the load cells are on channels 0–3. Directly on SDA/SCL works too: set
  `IMU_MUX_CHANNEL = -1`. The earlier ICM-20948 driver is still there: `IMU_TYPE`.
- **(!) Ground and supply:** the sheet has no wire from the 24 V `-V` / DFR0601 `P-` to
  the logic GND, and none to the ESP32's 5V/VIN. Both are needed.
- **Encoder voltage:** ENC+ comes from the DFR0601 VCC. If that is 5 V and the encoder
  outputs push-pull 5 V, put a divider (e.g. 10 k / 20 k) on each of the four encoder
  lines: ESP32 inputs are 3.3 V only. Open-collector encoders: pull up to 3V3 instead.
- **Pull-ups on GPIO34/35:** input-only pins, no internal pull-up: 4.7 k to 3V3.
- **Boot:** GPIO5 is a strapping pin. Fit 10 k pull-downs on PWM1/PWM2 (GPIO26/25) so the motors
  stay off while the ESP32 boots.
- **E-stop:** a normally-closed switch in the 24 V line to the DFR0601. The firmware
  does not read it (`pins::kEstop = -1`). With it open, a driven actuator does not move,
  which shows as a stall (Clear fault after closing it).
- The old 2x IBT-2 bench wiring is still supported: `#define ACT_DRIVER ACT_DRIVER_IBT2`.

## 2. What to configure

| When | Constant | What |
|---|---|---|
| Before power-up | `ACT_SUPPLY_V`, `ACT_VOLT_CAP` | supply voltage, voltage at full command (both 24 V; the actuators need more than 12 V to move) |
| | `IMU_TYPE`, `IMU_I2C_ADDR`, `IMU_MUX_CHANNEL` | BNO08x at 0x4A on mux channel 4; −1 = directly on the bus |
| After the IMU check | `IMU_BODY_FROM_CHIP` | how the chip is mounted (step 3) |
| After the load-cell check | `LOAD_CELL_MUX_CHANNEL`, `LOAD_CELL_SIGN` | which channel is which corner, and which cells count down |
| After the jog test | `ACT_ROLL_CHANNEL`, `ACT_ROLL_DIR`, `ACT_PITCH_DIR`, `ACT_ENC_SIGN`, `ACT_*_COUNTS_PER_DEG` | printed by the page (step 4) |
| After the Follow test | `FOLLOW_CH_SIGN` | pressing a side must lower that side |
| Tuning | `ADRC_B0`, `ADRC_WC`, `ADRC_WO`, `ADRC_HOLD_*`, `ACT_DEADBAND_V` | step 6 |
| Optional | `MAG_HARD_IRON`, `MAG_SOFT_IRON`, `IMU_USE_MAG` | step 7 |
| Already measured | `ACT_MM_PER_COUNT` (30.96 µm), `ACT_STROKE_COUNTS` (3228), `ACT_STALL_*` | |

## 3. IMU check (first, everything else depends on it)

The BNO08x is read by the sensor task every 10 ms (accelerometer + calibrated gyro; the hub's own
fused orientation is not used). The driver converts to the AHRS conventions: NED body axes
(x forward, y right, z down), accel as the gravity vector (level and still = (0, 0, +9.81)), gyro
rad/s, mag µT.

`IMU_BODY_FROM_CHIP = {+1, -2, -3}` means body x = chip X, body y = −chip Y, body z = −chip Z: the
chip with **its X arrow toward the front and its component side up**. Other mounts:

| Chip mounted | `IMU_BODY_FROM_CHIP` |
|---|---|
| X to the front, component side up | `{+1, -2, -3}` |
| X to the front, upside down | `{+1, +2, +3}` |
| X to the right, component side up | `{-2, +1, -3}` |
| X to the back, component side up | `{-1, +2, -3}` |
| X to the left, component side up | `{+2, -1, -3}` |

On the page's **IMU** card, with the actuators off:

1. Flat and still: accel ≈ (0, 0, +9.8). If z is negative, flip the third entry.
2. Lift the **front** edge: pitch goes **+**, accel x **negative**. Roll moves instead → x and y are
   swapped.
3. Press the **right** side down: roll goes **+**, accel y **positive**.
4. Turn the board clockwise seen from above: gyro z **+** while turning.

Then **Set level here** on a level platform. It stores the level offsets in NVS. Nothing else
changes them (homing doesn't).

## 4. Actuator identification and axis mapping

1. Actuator power on, voltage slider at 20–30 %. Hold **+** / **−** on actuator 1 and 2: the counts
   must change and go up for "+". No movement → 24 V, wiring, E-stop. No counts → encoder wiring and
   pull-ups.
2. **Identify actuators → Test actuator 1 / 2**: drives "+" for 1 s, measures the encoder and IMU
   change, drives back. After both it prints the mapping:
   ```
   constexpr uint8_t  ACT_ROLL_CHANNEL       = 2U;
   constexpr int8_t   ACT_ROLL_DIR           = -1;
   constexpr int8_t   ACT_PITCH_DIR          = -1;
   constexpr int8_t   ACT_ENC_SIGN[2]        = {+1, +1};
   constexpr float    ACT_ROLL_COUNTS_PER_DEG  = 113.0F;
   constexpr float    ACT_PITCH_COUNTS_PER_DEG = 113.0F;
   ```
   Paste into `build_config.h`, rebuild, upload. The test then says "Matches this firmware".
3. `ACT_MOTOR_SIGN` flips which H-bridge pin a "+" drive uses (the same as swapping the motor
   wires). Flipping it also needs `ACT_ENC_SIGN` and `ACT_*_DIR` flipped for that actuator.

The control code then only ever sees "u > 0 tilts the axis +, counts grow with + tilt".

## 5. Homing

Level the platform with the actuator 1/2 buttons, then **Home (4 / 2 / 4 / 3.5°)** (also what the
server's CALIBRATE runs) or **Home ± max tilt**. Keep clear. It tares the load cells, zeroes the
encoders, tilts each side until the IMU reads the target, records those encoder counts as the
limits and returns to the centre. Details: [control_loop.md](control_loop.md#homing-homingtick).
After that, **Tilt by axis** checks the mapping: roll + = back down, pitch + = left side down (IMU
axes as mounted).

Protections that are always on: limits once homed, stall (> 6 V with no count for 0.5 s →
actuator fault), 100 ms watchdog, 50 ms coast before reversing, tilt fault at 6° (not while
homing). After an actuator fault, find the cause, then **Clear fault**. Raw jog works in FAULT, so
a platform stuck past the tilt limit can be driven back.

## 6. Tuning

| Parameter | What it does | How to set it |
|---|---|---|
| `ADRC_B0` | the controller's plant model: tilt rate at full command [rad/s] | **b0 = actuator speed at `ACT_VOLT_CAP` [mm/s] ÷ lever arm [mm]**, or jog at 100 % and read the tilt rate (°/s ÷ 57.3). The current 20 is far too high, so the loop reacts slowly and overshoots |
| `ADRC_WC` | closed-loop bandwidth [rad/s] | raise until it overshoots, then back off ~30 % |
| `ADRC_WO` | observer bandwidth [rad/s] | 3–5 × `ADRC_WC`. Too high → noisy u |
| `ADRC_HOLD_ENTER_DEG` / `EXIT` | dead zone around the target (0.3 / 0.6°) | stops the hunt caused by the ~12 V deadband |
| `ACT_DEADBAND_V` | voltage added whenever moving | the smallest voltage that moves the actuator |
| Follow gain (page) | tilt per mm of CoP | default 0.02 °/mm (`PASSIVE_TILT_DEG_PER_MM`), at most 0.2 |
| `SESSION_UMAX_BY_LEVEL` | speed cap per difficulty | 60 % … 100 % |

Both axes use the same gains (`AdrcTuning{...}` twice in `bench_io.cpp`). If the lever arms differ,
give each axis its own b0 there.

## 7. Magnetometer

Roll and pitch don't need it. With `IMU_USE_MAG 0` (default) the AHRS gets a synthetic field
consistent with gravity, so motor currents and steel can't disturb roll and pitch. Yaw then only
drifts. To use the real one: calibrate it on the assembled board (e.g. MATLAB `magcal` on a
recording of the raw field in the chip frame), put the result in `MAG_HARD_IRON` /
`MAG_SOFT_IRON` (`m_cal = SOFT × (m_raw − HARD)`) and set `IMU_USE_MAG 1`. The page has no
calibration tool for it.

## 8. Files

- `src/hal/imu.cpp`: BNO08x, ICM-20948 and MMA8451 drivers, axis mapping, synthetic mag.
- `src/hal/actuators.cpp`: DFR0601 / IBT-2 driver: PWM (LEDC, 20 kHz), encoders (PCNT, x4),
  limits, stall, watchdog. The simulator variant is in the same file.
- `src/bench/bench_io.cpp`: jog, identification data, homing, Follow, session.
- `web_src/bench.html`: the page.
