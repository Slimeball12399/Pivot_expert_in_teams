# Peripheral simulator (`env:sim`)

`pio run -e sim -t upload` (then `-t uploadfs`) builds `env:release` with `PIVOT_SIM=1`. The IMU,
load cells, actuators and E-stop are replaced by one platform model (`src/sim/sim_world.*`) behind
the HAL, so the control core runs unchanged: sensor and control tasks, AHRS, ADRC, homing, session,
safety, telemetry and the game-server link.

**Never flash `env:sim` on a real board.** Telemetry does not mark its samples as simulated.

```mermaid
flowchart LR
    subgraph Real["unchanged firmware"]
        AHRS["AHRS"] --> CT["control core<br/>homing, Follow, session"]
        CT --> ADRC["ADRC"]
    end
    subgraph Sim["src/sim (PIVOT_SIM)"]
        W["platform model<br/>roll, pitch, rates<br/>person CoP"]
    end
    ADRC -- "SimActuators (by axis)" --> W
    W -- "SimImu::read" --> AHRS
    W -- "LoadCells::poll (raw counts)" --> CT
    W -- "estop::active" --> CT
```

## Model (`sim_world.cpp`)

| Part | Behaviour | Constants |
|---|---|---|
| Actuators | tilt rate = `u` × 10 °/s with a 50 ms first-order lag, end stops at ±5° | `act_rate_dps`, `kMotorTauS`, `kTravelDeg` |
| Encoders | 1000 counts per degree (`ACT_*_COUNTS_PER_DEG` is 1000 in this build) | `kCountsPerDeg` |
| IMU | gravity and the earth field (17, 0, 46 µT) rotated into the NED body frame, Euler rates → body rates, fixed gyro bias, Gaussian noise | `kGyroBias`, `k*Noise` |
| Load cells | a person (mass, lean, sway) whose CoP shifts 8 mm per degree downhill; bilinear split onto FL FR BL BR; raw = per-cell offset + kg × default scale + noise | `kCopPerDegMm`, `kCellOffset`, `kCellNoiseCounts` |
| E-stop | a virtual button, latched on poll | |

Nothing calls `sim::setParams()` at the moment, and the page has no simulator panel. So the model
keeps its defaults: **nobody on the board**, 10 °/s actuators, E-stop released. The load cells read
the per-cell offsets, which don't match the real `DEFAULT_LC_TARE`. Homing (which tares) or
**Tare** on the page zeroes them.

The `ADRC_B0` finding from the earlier simulator runs still applies: with `b0` equal to the
simulated actuator's real gain (10 °/s = 0.1745 rad/s), the tilt tracks within 0.01° RMS. With
`b0` = 20 it is slow and overshoots.
