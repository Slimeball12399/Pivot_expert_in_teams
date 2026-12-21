// Two self-locking linear actuators with Hall encoders on a DFR0601 (or 2x IBT-2).
// By AXIS (control code): u > 0 tilts the axis +, counts grow with + tilt (mapping in
// build_config.h). By CHANNEL (actuator 1, 2): unmapped, for the page's jog / identification.
#pragma once

#include <stdint.h>

enum class Axis : uint8_t { kRoll = 0, kPitch = 1 };

enum ActFault : uint8_t {
    kActOk = 0U,
    kActStall1 = 1U,
    kActStall2 = 2U,
    kActHomeTimeout = 3U,
    kActNoReverse = 4U,
    kActHomeEnc1 = 5U,
    kActHomeEnc2 = 6U,
};

struct ActuatorStatus {
    int32_t counts[2];
    float volts[2];
    bool homed;
    bool homing;
    uint8_t fault;
};

class IActuators {
public:
    virtual ~IActuators() = default;
    virtual bool begin() = 0;
    virtual void write(Axis axis, float cmd) = 0;
    virtual int32_t encoderCounts(Axis axis) = 0;
    virtual bool home() = 0;
    virtual bool available() const = 0;

    virtual void writeChannel(uint8_t /*ch*/, float /*cmd*/) {}
    virtual void status(ActuatorStatus* s) const { *s = ActuatorStatus{{0, 0}, {0.0F, 0.0F}, true, false, kActOk}; }
    virtual bool homing() const { return false; }
    virtual void stopHoming() {}
    virtual uint8_t fault() const { return kActOk; }
    virtual void clearFault() {}
    virtual void zeroHere() {}
    virtual void setStallCheck(bool /*on*/) {}
    virtual bool stallCheck() const { return true; }
    // Encoder limits per channel, from homing: a move further out is refused, back inwards is
    // allowed. Without them the symmetric ACT_SOFT_LIMIT_COUNTS apply.
    virtual void setLimits(const int32_t /*min*/[2], const int32_t /*max*/[2]) {}
    virtual void clearLimits() {}
};

class StubActuators final : public IActuators {
public:
    bool begin() override { return true; }
    void write(Axis axis, float cmd) override { last_[static_cast<int>(axis)] = cmd; }
    int32_t encoderCounts(Axis) override { return 0; }
    bool home() override { return true; }
    bool available() const override { return false; }
    float lastCommand(Axis axis) const { return last_[static_cast<int>(axis)]; }
private:
    float last_[2] = {0.0F, 0.0F};
};

IActuators& boardActuators();

// Enable gate + slew limit (ACTUATOR_MAX_SLEW_PER_S) + clamp. Not used by the control core.
class ActuatorOutput {
public:
    explicit ActuatorOutput(IActuators& hw) : hw_(hw) {}
    void apply(bool enabled, float u_roll, float u_pitch, float dt_s);
    void stopNow();
    float current(Axis a) const { return cur_[static_cast<int>(a)]; }
    bool moving() const;
private:
    IActuators& hw_;
    float cur_[2] = {0.0F, 0.0F};
};
