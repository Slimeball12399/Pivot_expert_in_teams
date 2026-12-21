// Platform model for env:sim behind the HAL: actuators move the tilt (with lag and end stops),
// the IMU sees that tilt (bias, noise), the load cells see a person whose CoP shifts downhill.
// Nothing calls setParams() at the moment, so the defaults (nobody on) apply.
#pragma once

#include <stdint.h>

#include "hal/imu.h"

namespace sim {
struct Params {
    bool person;
    float mass_kg;
    float lean_x_mm;
    float lean_y_mm;
    bool sway;
    bool estop;
    float act_rate_dps;
    uint8_t feet;
};

struct Truth {
    float roll_deg;
    float pitch_deg;
    float roll_rate_dps;
    float pitch_rate_dps;
    float act_cmd[2];
    float cop_x_mm;
    float cop_y_mm;
    float loads_kg[4];
};

void begin();
void step(float dt_s);

void setActuator(uint8_t axis, float cmd);
bool home();
int32_t encoderCounts(uint8_t axis);
void readImu(ImuReading* out);
int32_t loadRaw(uint8_t cell);
bool estopHeld();

Params params();
void setParams(const Params& p);
Truth truth();
}
