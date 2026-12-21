// Safety monitor: the highest-priority fault this tick. Thresholds are placeholders (build_config.h).
#pragma once

#include <stdint.h>

#include "app/events.h"

struct SafetyInputs {
    bool estop;
    float loads_kg[4];
    bool loads_fresh;
    bool cell_saturated;
    float roll_deg;
    float pitch_deg;
    bool imu_fresh;
    bool loop_overrun;
    bool check_loads;
    // Total-load range, only where loads drive anything (PASSIVE, ACTIVE): off in IDLE / FAULT so a
    // bad stored tare cannot lock the board in FAULT.
    bool check_load_range;
    // Off while homing: it tilts to the limits on purpose.
    bool skip_tilt;
    bool actuator_fault;
};

struct SafetyLimits {
    float tilt_fault_deg;
    float max_total_kg;
    float min_total_kg;
    uint32_t max_overruns;
};

class SafetyMonitor {
public:
    explicit SafetyMonitor(const SafetyLimits& lim) : lim_(lim) {}

    FaultCode check(const SafetyInputs& in);

    uint32_t consecutiveOverruns() const { return overruns_; }

private:
    SafetyLimits lim_;
    uint32_t overruns_ = 0U;
};
