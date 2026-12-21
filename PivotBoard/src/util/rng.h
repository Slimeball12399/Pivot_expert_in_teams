// Deterministic RNG (xorshift32) for the disturbance.
#pragma once

#include <stdint.h>

class IRng {
public:
    virtual ~IRng() = default;
    virtual uint32_t next() = 0;

    uint32_t range(uint32_t lo, uint32_t hi) {
        if (hi <= lo) { return lo; }
        const uint32_t span = hi - lo + 1U;
        return lo + (next() % span);
    }
    float uniform(float lo, float hi) {
        const float u = static_cast<float>(next() >> 8) / 16777215.0F;
        return lo + ((hi - lo) * u);
    }
};

class XorShift32 final : public IRng {
public:
    explicit XorShift32(uint32_t seed = 0x9E3779B9U) { reseed(seed); }
    void reseed(uint32_t seed) { state_ = (seed == 0U) ? 0x9E3779B9U : seed; }
    uint32_t next() override {
        uint32_t x = state_;
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
        state_ = x;
        return x;
    }
private:
    uint32_t state_;
};
