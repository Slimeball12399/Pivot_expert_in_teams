#include "control/safety_monitor.h"

#include <math.h>

FaultCode SafetyMonitor::check(const SafetyInputs& in) {
    overruns_ = in.loop_overrun ? (overruns_ + 1U) : 0U;

    if (in.estop) { return FaultCode::kEstop; }
    if (in.actuator_fault) { return FaultCode::kActuatorFault; }

    if (!in.imu_fresh) { return FaultCode::kImuTimeout; }
    if (isnan(in.roll_deg) || isnan(in.pitch_deg)) { return FaultCode::kSensorNaN; }
    if (!in.skip_tilt && ((fabsf(in.roll_deg) > lim_.tilt_fault_deg) || (fabsf(in.pitch_deg) > lim_.tilt_fault_deg))) {
        return FaultCode::kTiltLimit;
    }

    if (in.check_loads) {
        if (!in.loads_fresh) { return FaultCode::kLoadCellTimeout; }
        float total = 0.0F;
        for (int i = 0; i < 4; ++i) {
            if (isnan(in.loads_kg[i])) { return FaultCode::kSensorNaN; }
            total += in.loads_kg[i];
        }
        if (in.cell_saturated) { return FaultCode::kCellSaturated; }
        if (in.check_load_range && ((total > lim_.max_total_kg) || (total < lim_.min_total_kg))) {
            return FaultCode::kLoadSanity;
        }
    }

    if (overruns_ >= lim_.max_overruns) { return FaultCode::kLoopOverrun; }
    return FaultCode::kNone;
}
