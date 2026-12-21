// Centre of pressure, L = half span: x = L*((FR+BR) - (FL+BL)) / total (+ right),
// y = L*((FL+FR) - (BL+BR)) / total (+ front).
#pragma once

#include "build_config.h"

struct Cop {
    float x_mm;
    float y_mm;
    float total_kg;
    bool valid;
};

inline Cop computeCop(const float lc[4], float half_span_mm) {
    Cop c{0.0F, 0.0F, lc[0] + lc[1] + lc[2] + lc[3], false};
    if (c.total_kg >= PRESENCE_THRESHOLD_KG) {
        c.x_mm = half_span_mm * ((lc[1] + lc[3]) - (lc[0] + lc[2])) / c.total_kg;
        c.y_mm = half_span_mm * ((lc[0] + lc[1]) - (lc[2] + lc[3])) / c.total_kg;
        c.valid = true;
    }
    return c;
}
