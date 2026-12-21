// The packed 28 B telemetry sample (wire v2) and helpers to fill it.
#pragma once

#include <math.h>
#include <stdint.h>

#include "protocol/wire_format.h"

using Sample = wire::Sample;

// round-half-to-even, clamped to int16, NaN -> 0: as the Python encoder (wire_v2._i16).
inline int16_t toWireI16(float v, float scale) {
    if (isnan(v)) { return 0; }
    const float scaled = v * scale;
    if (scaled >= 32767.0F) { return 32767; }
    if (scaled <= -32768.0F) { return -32768; }
    return static_cast<int16_t>(nearbyintf(scaled));
}
inline int16_t angleToWire(float deg) { return toWireI16(deg, 100.0F); }
inline int16_t mmToWire(float mm) { return toWireI16(mm, 10.0F); }
inline float angleFromWire(int16_t v) { return static_cast<float>(v) / 100.0F; }
inline float mmFromWire(int16_t v) { return static_cast<float>(v) / 10.0F; }
