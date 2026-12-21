#include "control/attitude_estimator.h"

#include <string.h>

extern "C" {
#include "pivot_ahrs_ert_rtw/pivot_ahrs.h"
}

#include "build_config.h"

static_assert(CONTROL_RATE_HZ * AHRS_GENERATED_PERIOD_S > 0.999F &&
              CONTROL_RATE_HZ * AHRS_GENERATED_PERIOD_S < 1.001F,
              "control rate must match the AHRS generated sensor period");

void AttitudeEstimator::init() {
    pivot_ahrs_initialize();
}

void AttitudeEstimator::reset() {
    memset(&pivot_ahrs_DW, 0, sizeof(pivot_ahrs_DW));
}

void AttitudeEstimator::applyPeriod() const {
    if ((period_s_ > 0.0F) && (pivot_ahrs_DW.F.isInitialized == 1)) {
        pivot_ahrs_DW.F.pSensorPeriod = period_s_;
        pivot_ahrs_DW.F.pKalmanPeriod = period_s_;
    }
}

Attitude AttitudeEstimator::step(const ImuReading& imu) {
    memcpy(pivot_ahrs_U.accel, imu.accel, sizeof(pivot_ahrs_U.accel));
    memcpy(pivot_ahrs_U.gyro, imu.gyro, sizeof(pivot_ahrs_U.gyro));
    memcpy(pivot_ahrs_U.mag, imu.mag, sizeof(pivot_ahrs_U.mag));
    applyPeriod();
    pivot_ahrs_step();   // the first step after a reset initialises inside, so it alone uses 5 ms (negligible)
    applyPeriod();
    Attitude a{};
    a.roll_rad = pivot_ahrs_Y.euler[0];
    a.pitch_rad = pivot_ahrs_Y.euler[1];
    a.yaw_rad = pivot_ahrs_Y.euler[2];
    memcpy(a.rate, pivot_ahrs_Y.angvel, sizeof(a.rate));
    return a;
}
