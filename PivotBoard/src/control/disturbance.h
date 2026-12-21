// Active-mode disturbance, a port of the networking simulator's. Pure logic. One cell at a time
// (never the same twice): offset 50..100 % of wire::kDifficultyMaxBw[level], smoothstep ramp
// 1.0 .. 0.5 s, ramp + hold 3..8 s; eases back to 0 when not active.
// vector(): x = L*((oFR+oBR) - (oFL+oBL)), y = L*((oFL+oFR) - (oBL+oBR)), mm.
#pragma once

#include <stdint.h>

#include "util/rng.h"

class Disturbance {
public:
    static void timing(int level, float* ramp_s, float* hold_s);

    void reset();
    void step(float dt_s, bool active, int level, IRng& rng);

    const float* offsets() const { return offsets_; }
    bool nonZero() const;
    uint32_t id() const { return id_; }
    void vector(float half_span_mm, float* x_mm, float* y_mm) const;

private:
    void start(const float target[4], float ramp_s, float hold_s);

    float offsets_[4] = {0.0F, 0.0F, 0.0F, 0.0F};
    float from_[4] = {0.0F, 0.0F, 0.0F, 0.0F};
    float to_[4] = {0.0F, 0.0F, 0.0F, 0.0F};
    float t_ = 0.0F;
    float ramp_ = 1.0F;
    float hold_ = 0.0F;
    uint32_t id_ = 0U;
    int last_cell_ = -1;
};
