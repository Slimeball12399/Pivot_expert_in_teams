#include "control/balance_algo/adrc_balance.h"

#include <math.h>
#include <string.h>

#include "build_config.h"
#include "control/cop.h"

namespace {
constexpr float kRadPerDeg = 0.017453292519943295F;

float clampAbs(float v, float lim) {
    if (v > lim) { return lim; }
    if (v < -lim) { return -lim; }
    return v;
}
}

AdrcBalanceAlgo::AdrcBalanceAlgo(const AdrcTuning& roll, const AdrcTuning& pitch, float ts_s) {
    pivot_adrc_initialize();
    initAxis(&roll_, roll, ts_s);
    initAxis(&pitch_, pitch, ts_s);
}

void AdrcBalanceAlgo::initAxis(Axis* ax, const AdrcTuning& t, float ts) {
    memset(ax, 0, sizeof(*ax));
    ax->in.b0 = t.b0;
    ax->in.Kp = t.wc;
    ax->in.lambda1 = 2.0F * t.wo;   // bandwidth parameterisation
    ax->in.lambda2 = t.wo * t.wo;
    ax->in.Ts = ts;
    ax->in.Umax = t.umax;
}

float AdrcBalanceAlgo::stepAxis(Axis* ax, float setpoint, float measured) {
    ax->in.r = setpoint;
    ax->in.y = measured;
    pivot_adrc_DW = ax->state;
    pivot_adrc_U = ax->in;
    pivot_adrc_step();
    ax->state = pivot_adrc_DW;
    return (ax->in.Umax > 0.0F) ? (pivot_adrc_Y.u / ax->in.Umax) : 0.0F;
}

void AdrcBalanceAlgo::reset(float roll_rad, float pitch_rad) {
    roll_.state.x1 = roll_rad;
    roll_.state.x2 = 0.0F;
    pitch_.state.x1 = pitch_rad;
    pitch_.state.x2 = 0.0F;
}

BalanceOutputs AdrcBalanceAlgo::step(const BalanceInputs& in) {
    const Cop disturbed = computeCop(in.loads_kg, HALF_SPAN_MM);
    const Cop raw = computeCop(in.raw_loads_kg, HALF_SPAN_MM);
    float sp_roll_deg = 0.0F;
    float sp_pitch_deg = 0.0F;
    if (in.follow_cop) {
        if (raw.valid) {
            sp_roll_deg = clampAbs(PASSIVE_TILT_DEG_PER_MM * raw.x_mm, MAX_TILT_DEG);
            sp_pitch_deg = clampAbs(-PASSIVE_TILT_DEG_PER_MM * raw.y_mm, MAX_TILT_DEG);
        }
    } else if (disturbed.valid && raw.valid) {
        sp_roll_deg = clampAbs(BALANCE_TILT_DEG_PER_MM * (disturbed.x_mm - raw.x_mm), MAX_TILT_DEG);
        sp_pitch_deg = clampAbs(-BALANCE_TILT_DEG_PER_MM * (disturbed.y_mm - raw.y_mm), MAX_TILT_DEG);
    }
    if (in.sp_override) {
        sp_roll_deg = clampAbs(in.sp_roll_rad / kRadPerDeg, MAX_TILT_DEG);
        sp_pitch_deg = clampAbs(in.sp_pitch_rad / kRadPerDeg, MAX_TILT_DEG);
    }
    BalanceOutputs out{};
    out.sp_roll_rad = sp_roll_deg * kRadPerDeg;
    out.sp_pitch_rad = sp_pitch_deg * kRadPerDeg;
    out.u_roll = stepAxis(&roll_, out.sp_roll_rad, in.roll_rad);
    out.u_pitch = stepAxis(&pitch_, out.sp_pitch_rad, in.pitch_rad);
    out.est_angle_rad[0] = roll_.state.x1;
    out.est_angle_rad[1] = pitch_.state.x1;
    out.est_dist[0] = roll_.state.x2;
    out.est_dist[1] = pitch_.state.x2;
    return out;
}
