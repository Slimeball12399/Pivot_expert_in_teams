#include "control/disturbance.h"

#include <math.h>

#include "protocol/wire_format.h"

void Disturbance::timing(int level, float* ramp_s, float* hold_s) {
    const int lvl = (level < 1) ? 1 : ((level > 5) ? 5 : level);
    *ramp_s = 1.0F - (0.125F * static_cast<float>(lvl - 1));
    *hold_s = 5.5F - *ramp_s;
}

void Disturbance::reset() {
    for (int i = 0; i < 4; ++i) { offsets_[i] = from_[i] = to_[i] = 0.0F; }
    t_ = 0.0F;
    ramp_ = 1.0F;
    hold_ = 0.0F;
    last_cell_ = -1;
}

void Disturbance::start(const float target[4], float ramp_s, float hold_s) {
    for (int i = 0; i < 4; ++i) {
        from_[i] = offsets_[i];
        to_[i] = target[i];
    }
    t_ = 0.0F;
    ramp_ = ramp_s;
    hold_ = hold_s;
}

bool Disturbance::nonZero() const {
    for (float o : offsets_) {
        if (fabsf(o) > 1e-4F) { return true; }
    }
    return false;
}

void Disturbance::step(float dt_s, bool active, int level, IRng& rng) {
    t_ += dt_s;
    if (!active) {
        const bool any = (to_[0] != 0.0F) || (to_[1] != 0.0F) || (to_[2] != 0.0F) || (to_[3] != 0.0F);
        if (any) {
            const float zero[4] = {0.0F, 0.0F, 0.0F, 0.0F};
            start(zero, 1.0F, 0.0F);
        }
        last_cell_ = -1;
    } else if (t_ >= (ramp_ + hold_)) {
        const int lvl = (level < 1) ? 1 : ((level > 5) ? 5 : level);
        const float limit = wire::kDifficultyMaxBw[lvl];
        float ramp = 0.0F;
        float hold = 0.0F;
        timing(lvl, &ramp, &hold);
        int cell = static_cast<int>(rng.range(0U, 3U));
        if (last_cell_ >= 0) {
            cell = static_cast<int>(rng.range(0U, 2U));
            if (cell >= last_cell_) { ++cell; }
        }
        last_cell_ = cell;
        float target[4] = {0.0F, 0.0F, 0.0F, 0.0F};
        target[cell] = limit * rng.uniform(0.5F, 1.0F);
        start(target, ramp, rng.uniform(3.0F, 8.0F) - ramp);
        ++id_;
    }
    float k = (ramp_ > 0.0F) ? fminf(1.0F, t_ / ramp_) : 1.0F;
    k = k * k * (3.0F - (2.0F * k));
    for (int i = 0; i < 4; ++i) { offsets_[i] = from_[i] + ((to_[i] - from_[i]) * k); }
}

void Disturbance::vector(float half_span_mm, float* x_mm, float* y_mm) const {
    const float* o = offsets_;
    *x_mm = half_span_mm * ((o[1] + o[3]) - (o[0] + o[2]));
    *y_mm = half_span_mm * ((o[0] + o[1]) - (o[2] + o[3]));
}
