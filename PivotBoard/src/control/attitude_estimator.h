// Wraps the generated Kalman AHRS (lib/control/pivot_ahrs_ert_rtw), generated for 5 ms.
#pragma once

#include "hal/imu.h"

struct Attitude {
    float roll_rad;
    float pitch_rad;
    float yaw_rad;
    float rate[3];
};

class AttitudeEstimator {
public:
    void init();
    void reset();
    Attitude step(const ImuReading& imu);
    // Step period other than the generated 5 ms (the control core uses 10 ms). The filter reads
    // pSensorPeriod / pKalmanPeriod every step; its only other use is negligible. 0 = keep 5 ms.
    void setPeriod(float period_s) { period_s_ = period_s; }

private:
    void applyPeriod() const;
    float period_s_ = 0.0F;
};
