# Hardware and HAL

Wiring, bring-up and tuning steps: [hardware_bringup.md](hardware_bringup.md).

## Topology

```mermaid
flowchart LR
    subgraph ESP["ESP32-WROOM-32"]
        I2C["I²C, SDA 21 · SCL 22, 400 kHz"]
        PCNT["PCNT (encoders)"]
        PWM["LEDC PWM 20 kHz + INA / INB"]
    end
    I2C --> MUX["TCA9548A (0x70)"]
    MUX -- "ch 3" --> FL["NAU7802 (0x2A): FL"]
    MUX -- "ch 1" --> FR["NAU7802: FR"]
    MUX -- "ch 2" --> BL["NAU7802: BL"]
    MUX -- "ch 0" --> BR["NAU7802: BR"]
    MUX -- "ch 4" --> IMU["BNO08x (0x4A)"]
    PWM --> DRV["DFR0601 dual H-bridge"]
    DRV --> A1["actuator 1 (M1)"]
    DRV --> A2["actuator 2 (M2)"]
    A1 -- "A/B" --> PCNT
    A2 -- "A/B" --> PCNT
```

The four NAU7802s share address 0x2A, so they sit behind the mux. Cell order is **FL, FR, BL, BR**
everywhere (arrays, NVS, CoP). The mux channel per cell is `LOAD_CELL_MUX_CHANNEL` = {3, 1, 2, 0}.
BR counts down under load, so `LOAD_CELL_SIGN` = {1, 1, 1, −1}.

## Pins (`include/pins.h`, as wired)

| Constant | GPIO | Use |
|---|---|---|
| `kI2cSda` / `kI2cScl` | 21 / 22 | I²C |
| `kAct1Pwm` / `kAct1InA` / `kAct1InB` | 26 / 5 / 4 | DFR0601 channel 1 (actuator 1) |
| `kAct1EncA` / `kAct1EncB` | 34 / 35 | actuator 1 encoder (input-only: external pull-ups) |
| `kAct2Pwm` / `kAct2InA` / `kAct2InB` | 25 / 18 / 19 | DFR0601 channel 2 (actuator 2) |
| `kAct2EncA` / `kAct2EncB` | 32 / 33 | actuator 2 encoder (internal pull-ups) |
| `kEstop` | −1 | not read: the E-stop is a switch in the 24 V line |
| `kImuInt` | −1 | not used (the IMU is polled) |

`ACT_DRIVER_IBT2` selects the old 2 × IBT-2 bench pinout instead.

## Load cells (`hal/load_cells.*`, `hal/nau7802.*`)

- **Init** (blocking, a few hundred ms): reset, power up, LDO 3.3 V, gain 128, **320 SPS**,
  AFE offset calibration. One cell can be re-initialised alone.
- **Poll** (sensor task, every 10 ms): switch the mux to each cell, read it only if a conversion is
  ready, so it never waits. `kg = max(0, (raw − tare) / scale)`. `fresh` = every cell converted
  within 100 ms. Saturated = |raw| ≥ 8 300 000.
- Tare and scale come from NVS. If nothing was saved under the current `LC_CAL_VERSION`, the
  `DEFAULT_LC_*` values from the 2026-12-15 calibration are used.

## IMU (`hal/imu.*`)

`IImu::read()` returns accel (m/s², gravity vector: level = (0, 0, +9.81)), gyro (rad/s) and mag (µT)
in the NED body frame (x forward, y right, z down), as the AHRS expects. Chip → body is
`IMU_BODY_FROM_CHIP`. `boardImu()` returns the driver chosen by `IMU_TYPE`:

| Driver | Notes |
|---|---|
| **BNO08x** (default) | SH-2 hub. Accelerometer, calibrated gyro and (only with `IMU_USE_MAG`) uncalibrated magnetometer reports. Report interval `IMU_BNO_REPORT_US`: 10 ms in the bench build, 5 ms in the release build (the control core reads at 100 Hz in both). Its own sensor callback decodes every report. A hub reset is detected and the reports are re-enabled |
| ICM-20948 | earlier part, Adafruit ICM20X |
| MMA8451 | accelerometer only (gyro 0) |
| simulated | `env:sim` |

Without `IMU_USE_MAG` the magnetometer input is a synthetic field consistent with the measured
gravity (reference field 17 / 0 / 46 µT).

## Actuators (`hal/actuators.*`)

Two self-locking linear actuators with Hall encoders on a DFR0601. `IActuators` has two views:

- **By axis** (roll, pitch): `write(axis, u)`, `u > 0` tilts that axis +. Mapping: `ACT_ROLL_CHANNEL`,
  `ACT_ROLL_DIR`, `ACT_PITCH_DIR`, `ACT_ENC_SIGN`, `ACT_MOTOR_SIGN`.
- **By channel** (actuator 1, 2): `writeChannel(ch, u)`, unmapped. Used for the page's raw jog.

Output: `|V| = ACT_DEADBAND_V + |u| × (ACT_VOLT_CAP − ACT_DEADBAND_V)` (deadband 0, cap 24 V),
duty = `V / ACT_SUPPLY_V` (24 V). INA = 1 / INB = 0 for "+", the reverse for "−", both 0 = brake. Protections:
limits (`setLimits` from homing; ±`ACT_SOFT_LIMIT_COUNTS` around a zero before that), 50 ms coast
before reversing, stall fault (> 6 V, no count for 500 ms), 100 ms watchdog. Encoders: PCNT, x4,
`ACT_MM_PER_COUNT` = 30.96 µm.

Faults (`ActFault`): 1 / 2 stall actuator 1 / 2, 3 home timeout, 4 no reverse pin, 5 / 6 homing
encoder actuator 1 / 2. Cleared by Clear fault / CLEAR_FAULT.

## E-stop (`hal/estop.*`)

The ISR latches an atomic flag, and the safety monitor reads it as the highest-priority fault. The
pin is `-1`, so the firmware does not see the E-stop. It only cuts the actuator power, and a driven
actuator then shows up as a stall.

## Generated control code (`lib/control`)

| Model | Used by | Notes |
|---|---|---|
| `pivot_ahrs` | `AttitudeEstimator` | Kalman AHRS (`ahrsfilter`), generated for 5 ms, run at 10 ms via `setPeriod`. Reset by zeroing `pivot_ahrs_DW` |
| `pivot_adrc` | `AdrcBalanceAlgo` | first-order ADRC (ESO + P law + saturation), singleton, state swapped per axis |

Both are used unmodified. `lib/control/library.json` builds only their `.c` files.
`main_loop_example.c` is the reference for the state swapping.
