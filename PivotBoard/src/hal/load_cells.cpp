#include "hal/load_cells.h"

#include <Arduino.h>
#include <math.h>
#include <stdlib.h>

#include "build_config.h"
#include "hal/nau7802.h"
#include "util/log.h"
#if PIVOT_SIM
#include "sim/sim_world.h"
#endif

namespace {
constexpr const char* TAG = "lc";
}

bool LoadCells::selectChannel(uint8_t ch) {
    wire_.beginTransmission(TCA9548A_ADDR);
    wire_.write(static_cast<uint8_t>(1U << ch));
    return wire_.endTransmission() == 0;
}

uint8_t LoadCells::begin() {
#if PIVOT_SIM
    ok_mask_ = 0x0FU;
    for (uint32_t& t : last_ms_) { t = millis(); }
    LOGI(TAG, "load cells SIMULATED: mask=0xF");
    return ok_mask_;
#endif
    ok_mask_ = 0U;
    Nau7802 adc(wire_);
    const uint32_t now = millis();
    for (uint8_t i = 0U; i < 4U; ++i) {
        if (!selectChannel(LOAD_CELL_MUX_CHANNEL[i])) {
            LOGE(TAG, "TCA9548A not responding at 0x%02X", TCA9548A_ADDR);
            break;
        }
        if (adc.begin()) {
            ok_mask_ = static_cast<uint8_t>(ok_mask_ | (1U << i));
            last_ms_[i] = now;
        } else {
            LOGE(TAG, "NAU7802 #%u (mux ch %u) init failed", i, LOAD_CELL_MUX_CHANNEL[i]);
        }
    }
    LOGI(TAG, "load cells up: mask=0x%X", ok_mask_);
    return ok_mask_;
}

uint8_t LoadCells::beginCell(uint8_t i) {
    if (i >= 4U) { return ok_mask_; }
    const uint8_t bit = static_cast<uint8_t>(1U << i);
#if PIVOT_SIM
    ok_mask_ = static_cast<uint8_t>(ok_mask_ | bit);
    last_ms_[i] = millis();
    return ok_mask_;
#endif
    Nau7802 adc(wire_);
    if (selectChannel(LOAD_CELL_MUX_CHANNEL[i]) && adc.begin()) {
        ok_mask_ = static_cast<uint8_t>(ok_mask_ | bit);
        last_ms_[i] = millis();
        LOGI(TAG, "NAU7802 #%u (mux ch %u) re-initialised: mask=0x%X", i, LOAD_CELL_MUX_CHANNEL[i], ok_mask_);
    } else {
        ok_mask_ = static_cast<uint8_t>(ok_mask_ & static_cast<uint8_t>(~bit));
        LOGE(TAG, "NAU7802 #%u (mux ch %u) re-init failed", i, LOAD_CELL_MUX_CHANNEL[i]);
    }
    return ok_mask_;
}

void LoadCells::setCalibration(const float tare[4], const float scale[4]) {
    for (int i = 0; i < 4; ++i) {
        tare_[i] = tare[i];
        scale_[i] = (fabsf(scale[i]) > 1e-6F) ? scale[i] : DEFAULT_LC_SCALE[i];
    }
}

void LoadCells::poll(uint32_t now_ms, LoadCellReading* out, uint8_t read_mask) {
    Nau7802 adc(wire_);
    out->fresh = true;
    out->saturated = false;
    out->total_kg = 0.0F;
    for (uint8_t i = 0U; i < 4U; ++i) {
        out->new_data[i] = false;
        if ((((ok_mask_ >> i) & 1U) != 0U) && (((read_mask >> i) & 1U) != 0U)) {
#if PIVOT_SIM
            raw_[i] = sim::loadRaw(i);
            last_ms_[i] = now_ms;
            out->new_data[i] = true;
#else
            if (selectChannel(LOAD_CELL_MUX_CHANNEL[i]) && adc.dataReady()) {
                int32_t v = 0;
                if (adc.readRaw(&v)) {
                    raw_[i] = static_cast<int32_t>(LOAD_CELL_SIGN[i]) * v;
                    last_ms_[i] = now_ms;
                    out->new_data[i] = true;
                }
            }
#endif
        }
        if ((now_ms - last_ms_[i]) > LOAD_CELL_TIMEOUT_MS) { out->fresh = false; }
        if (abs(raw_[i]) >= NAU7802_SATURATION_COUNTS) { out->saturated = true; }
        out->raw[i] = raw_[i];
        // A cell cannot carry negative load: below zero (drift, tare offset) counts as 0.
        out->kg[i] = fmaxf(0.0F, (static_cast<float>(raw_[i]) - tare_[i]) / scale_[i]);
        out->total_kg += out->kg[i];
    }
    if (ok_mask_ != 0x0FU) { out->fresh = false; }
    out->ok_mask = ok_mask_;
}
