// IMU interface. read() gives what pivot_ahrs expects: NED body frame (x forward, y right,
// z down), accel m/s^2 (level = 0, 0, +9.81), gyro rad/s, mag uT. Axis remapping belongs in
// the driver, never in the control code.
#pragma once

#include <stdint.h>

struct ImuReading {
    float accel[3];
    float gyro[3];
    float mag[3];
};

class IImu {
public:
    virtual ~IImu() = default;
    virtual bool begin() = 0;
    virtual bool read(ImuReading* out) = 0;
    virtual const char* name() const = 0;
    virtual bool isStub() const { return false; }
    virtual bool rawMag(float /*out*/[3]) const { return false; }
    virtual uint32_t selfResets() const { return 0U; }
    virtual uint32_t reportCount() const { return 0U; }
    virtual uint32_t packetReads() const { return 0U; }
};

class StubImu final : public IImu {
public:
    bool begin() override { return true; }
    bool read(ImuReading* out) override;
    const char* name() const override { return "stub (IMU part TBD)"; }
    bool isStub() const override { return true; }
};

IImu& boardImu();
