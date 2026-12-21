#include "sim/sim_world.h"

#include "build_config.h"

#if PIVOT_SIM

#include <Arduino.h>
#include <math.h>

namespace sim {
namespace {
constexpr float kPi = 3.14159265358979F;
constexpr float kRadPerDeg = kPi / 180.0F;
constexpr float kGravity = 9.81F;

constexpr float kMotorTauS = 0.05F;
constexpr float kTravelDeg = 5.0F;
constexpr float kCountsPerDeg = 1000.0F;
constexpr float kCopPerDegMm = 8.0F;
constexpr float kMagNed[3] = {17.0F, 0.0F, 46.0F};
constexpr float kGyroBias[3] = {0.004F, -0.003F, 0.002F};
constexpr float kAccelNoise = 0.03F;
constexpr float kGyroNoise = 0.003F;
constexpr float kMagNoise = 0.3F;
constexpr float kCellNoiseCounts = 15.0F;
constexpr int32_t kCellOffset[4] = {12000, -8000, 5000, 21000};

portMUX_TYPE g_mux = portMUX_INITIALIZER_UNLOCKED;
Params g_params = {false, 75.0F, 0.0F, 0.0F, true, false, 10.0F, 0U};

float g_roll = 0.0F;
float g_pitch = 0.0F;
float g_rate[2] = {0.0F, 0.0F};
float g_cmd[2] = {0.0F, 0.0F};
uint8_t g_home_ticks = 0U;
float g_t = 0.0F;
float g_loads[4] = {0.0F, 0.0F, 0.0F, 0.0F};
float g_cop[2] = {0.0F, 0.0F};
Truth g_truth = {};

uint32_t g_rng = 0x9E3779B9U;
float uniform01() {
    g_rng ^= g_rng << 13;
    g_rng ^= g_rng >> 17;
    g_rng ^= g_rng << 5;
    return (static_cast<float>(g_rng >> 8) + 0.5F) * (1.0F / 16777216.0F);
}
float gauss(float sigma) {
    const float u1 = uniform01();
    const float u2 = uniform01();
    return sigma * sqrtf(-2.0F * logf(u1)) * cosf(2.0F * kPi * u2);
}

float clampf(float v, float lo, float hi) { return (v < lo) ? lo : ((v > hi) ? hi : v); }

void nedToBody(const float v[3], float phi, float theta, float out[3]) {
    const float cp = cosf(phi), sp = sinf(phi), ct = cosf(theta), st = sinf(theta);
    const float x1 = (ct * v[0]) - (st * v[2]);
    const float z1 = (st * v[0]) + (ct * v[2]);
    out[0] = x1;
    out[1] = (cp * v[1]) + (sp * z1);
    out[2] = (-sp * v[1]) + (cp * z1);
}

void updatePerson(const Params& p) {
    if (!p.person || (p.mass_kg <= 0.0F)) {
        for (float& l : g_loads) { l = 0.0F; }
        g_cop[0] = 0.0F;
        g_cop[1] = 0.0F;
        return;
    }
    float sx = 0.0F, sy = 0.0F;
    if (p.sway) {
        const float w = 2.0F * kPi * g_t;
        sx = (6.0F * sinf(0.31F * w)) + (3.0F * sinf((0.73F * w) + 1.0F));
        sy = (8.0F * sinf((0.23F * w) + 0.5F)) + (3.0F * sinf(0.61F * w));
    }
    // Roll + = right side down -> weight moves right; pitch + = front up -> weight moves back.
    const float lim = HALF_SPAN_MM * 0.95F;
    g_cop[0] = clampf(p.lean_x_mm + sx + (kCopPerDegMm * g_roll / kRadPerDeg), -lim, lim);
    g_cop[1] = clampf(p.lean_y_mm + sy - (kCopPerDegMm * g_pitch / kRadPerDeg), -lim, lim);
    const float a = g_cop[0] / HALF_SPAN_MM;
    const float b = g_cop[1] / HALF_SPAN_MM;
    if ((p.feet & 0x0FU) == 0U) {
        const float m = p.mass_kg * 0.25F;
        g_loads[0] = m * (1.0F - a) * (1.0F + b);
        g_loads[1] = m * (1.0F + a) * (1.0F + b);
        g_loads[2] = m * (1.0F - a) * (1.0F - b);
        g_loads[3] = m * (1.0F + a) * (1.0F - b);
        return;
    }
    constexpr float kSx[4] = {-1.0F, 1.0F, -1.0F, 1.0F};
    constexpr float kSy[4] = {1.0F, 1.0F, -1.0F, -1.0F};
    float w[4];
    float sum = 0.0F;
    for (int i = 0; i < 4; ++i) {
        w[i] = (((p.feet >> i) & 1U) != 0U) ? clampf(1.0F + (kSx[i] * a) + (kSy[i] * b), 0.05F, 3.0F) : 0.0F;
        sum += w[i];
    }
    for (int i = 0; i < 4; ++i) { g_loads[i] = p.mass_kg * w[i] / sum; }
    g_cop[0] = HALF_SPAN_MM * ((g_loads[1] + g_loads[3]) - (g_loads[0] + g_loads[2])) / p.mass_kg;
    g_cop[1] = HALF_SPAN_MM * ((g_loads[0] + g_loads[1]) - (g_loads[2] + g_loads[3])) / p.mass_kg;
}
}

void begin() { g_rng ^= static_cast<uint32_t>(micros()); }

void step(float dt_s) {
    g_t += dt_s;
    Params p;
    portENTER_CRITICAL(&g_mux);
    p = g_params;
    portEXIT_CRITICAL(&g_mux);
    const float travel = kTravelDeg * kRadPerDeg;
    float* angle[2] = {&g_roll, &g_pitch};
    const bool homing = g_home_ticks > 0U;
    if (homing) { --g_home_ticks; }
    for (int i = 0; i < 2; ++i) {
        const float cmd = homing ? clampf(-(*angle[i] / kRadPerDeg) / 0.5F, -1.0F, 1.0F) : g_cmd[i];
        const float target = cmd * p.act_rate_dps * kRadPerDeg;
        g_rate[i] += (target - g_rate[i]) * (dt_s / kMotorTauS);
        *angle[i] += g_rate[i] * dt_s;
        if (fabsf(*angle[i]) >= travel) {
            *angle[i] = (*angle[i] > 0.0F) ? travel : -travel;
            g_rate[i] = 0.0F;
        }
    }
    updatePerson(p);

    Truth t{};
    t.roll_deg = g_roll / kRadPerDeg;
    t.pitch_deg = g_pitch / kRadPerDeg;
    t.roll_rate_dps = g_rate[0] / kRadPerDeg;
    t.pitch_rate_dps = g_rate[1] / kRadPerDeg;
    t.act_cmd[0] = g_cmd[0];
    t.act_cmd[1] = g_cmd[1];
    t.cop_x_mm = g_cop[0];
    t.cop_y_mm = g_cop[1];
    for (int i = 0; i < 4; ++i) { t.loads_kg[i] = g_loads[i]; }
    portENTER_CRITICAL(&g_mux);
    g_truth = t;
    portEXIT_CRITICAL(&g_mux);
}

void setActuator(uint8_t axis, float cmd) {
    if (axis < 2U) { g_cmd[axis] = clampf(isnan(cmd) ? 0.0F : cmd, -1.0F, 1.0F); }
}

bool home() {
    g_home_ticks = 3U;
    const float tol = 0.02F * kRadPerDeg;
    return (fabsf(g_roll) < tol) && (fabsf(g_pitch) < tol) && (fabsf(g_rate[0]) < tol) && (fabsf(g_rate[1]) < tol);
}

int32_t encoderCounts(uint8_t axis) {
    const float a = (axis == 0U) ? g_roll : g_pitch;
    return static_cast<int32_t>(lroundf((a / kRadPerDeg) * kCountsPerDeg));
}

void readImu(ImuReading* out) {
    const float g_ned[3] = {0.0F, 0.0F, kGravity};
    float acc[3], mag[3];
    nedToBody(g_ned, g_roll, g_pitch, acc);
    nedToBody(kMagNed, g_roll, g_pitch, mag);
    const float body[3] = {g_rate[0], cosf(g_roll) * g_rate[1], -sinf(g_roll) * g_rate[1]};
    for (int i = 0; i < 3; ++i) {
        out->accel[i] = acc[i] + gauss(kAccelNoise);
        out->gyro[i] = body[i] + kGyroBias[i] + gauss(kGyroNoise);
        out->mag[i] = mag[i] + gauss(kMagNoise);
    }
}

int32_t loadRaw(uint8_t cell) {
    if (cell > 3U) { return 0; }
    const float counts = static_cast<float>(kCellOffset[cell]) + (g_loads[cell] * DEFAULT_LC_SCALE_COUNTS_PER_KG) +
                         gauss(kCellNoiseCounts);
    return static_cast<int32_t>(lroundf(counts));
}

bool estopHeld() {
    portENTER_CRITICAL(&g_mux);
    const bool held = g_params.estop;
    portEXIT_CRITICAL(&g_mux);
    return held;
}

Params params() {
    portENTER_CRITICAL(&g_mux);
    const Params p = g_params;
    portEXIT_CRITICAL(&g_mux);
    return p;
}

void setParams(const Params& p) {
    Params q = p;
    q.mass_kg = clampf(q.mass_kg, 0.0F, 200.0F);
    q.act_rate_dps = clampf(q.act_rate_dps, 0.5F, 200.0F);
    q.feet = static_cast<uint8_t>(q.feet & 0x0FU);
    q.lean_x_mm = clampf(q.lean_x_mm, -HALF_SPAN_MM, HALF_SPAN_MM);
    q.lean_y_mm = clampf(q.lean_y_mm, -HALF_SPAN_MM, HALF_SPAN_MM);
    portENTER_CRITICAL(&g_mux);
    g_params = q;
    portEXIT_CRITICAL(&g_mux);
}

Truth truth() {
    portENTER_CRITICAL(&g_mux);
    const Truth t = g_truth;
    portEXIT_CRITICAL(&g_mux);
    return t;
}
}

#endif
