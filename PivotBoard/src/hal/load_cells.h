// 4x NAU7802 behind a TCA9548A mux, order FL, FR, BL, BR. poll() reads only cells with a
// conversion ready, so it never waits.
#pragma once

#include <Wire.h>
#include <stdint.h>

struct LoadCellReading {
    int32_t raw[4];
    float kg[4];
    float total_kg;
    bool fresh;
    bool new_data[4];
    bool saturated;
    uint8_t ok_mask;
};

class LoadCells {
public:
    explicit LoadCells(TwoWire& wire) : wire_(wire) {}

    uint8_t begin();
    uint8_t beginCell(uint8_t i);
    uint8_t okMask() const { return ok_mask_; }
    uint32_t lastConversionMs(uint8_t i) const { return (i < 4U) ? last_ms_[i] : 0U; }

    void setCalibration(const float tare[4], const float scale[4]);

    void poll(uint32_t now_ms, LoadCellReading* out, uint8_t read_mask = 0x0FU);

private:
    bool selectChannel(uint8_t ch);

    TwoWire& wire_;
    uint8_t ok_mask_ = 0U;
    int32_t raw_[4] = {0, 0, 0, 0};
    uint32_t last_ms_[4] = {0, 0, 0, 0};
    float tare_[4] = {0, 0, 0, 0};
    float scale_[4] = {1, 1, 1, 1};
};
