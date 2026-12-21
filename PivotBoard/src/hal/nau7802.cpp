#include "hal/nau7802.h"

#include <Arduino.h>

#include "build_config.h"

namespace {
// Registers / bits (NAU7802 datasheet rev 1.7).
constexpr uint8_t REG_PU_CTRL = 0x00;
constexpr uint8_t REG_CTRL1   = 0x01;
constexpr uint8_t REG_CTRL2   = 0x02;
constexpr uint8_t REG_ADCO_B2 = 0x12;
constexpr uint8_t REG_ADC     = 0x15;
constexpr uint8_t REG_POWER   = 0x1C;

constexpr uint8_t PU_RR   = 1U << 0;
constexpr uint8_t PU_PUD  = 1U << 1;
constexpr uint8_t PU_PUA  = 1U << 2;
constexpr uint8_t PU_PUR  = 1U << 3;
constexpr uint8_t PU_CS   = 1U << 4;
constexpr uint8_t PU_CR   = 1U << 5;
constexpr uint8_t PU_AVDDS = 1U << 7;

constexpr uint8_t CTRL1_GAIN_MASK = 0x07;
constexpr uint8_t CTRL1_GAIN_128  = 0x07;
constexpr uint8_t CTRL1_VLDO_MASK = 0x38;
constexpr uint8_t CTRL1_VLDO_3V3  = 0x04U << 3;

constexpr uint8_t CTRL2_CALS     = 1U << 2;
constexpr uint8_t CTRL2_CAL_ERR  = 1U << 3;
constexpr uint8_t CTRL2_CRS_MASK = 0x70;
constexpr uint8_t CTRL2_CRS_320  = 0x07U << 4;

constexpr uint8_t ADC_CHPS_OFF = 0x30;
constexpr uint8_t POWER_PGA_CAP_EN = 1U << 7;

constexpr uint32_t POWERUP_TIMEOUT_MS = 50U;
constexpr uint32_t CAL_TIMEOUT_MS = 1000U;
}

bool Nau7802::writeReg(uint8_t reg, uint8_t val) {
    wire_.beginTransmission(NAU7802_ADDR);
    wire_.write(reg);
    wire_.write(val);
    return wire_.endTransmission() == 0;
}

bool Nau7802::readReg(uint8_t reg, uint8_t* val) {
    wire_.beginTransmission(NAU7802_ADDR);
    wire_.write(reg);
    if (wire_.endTransmission(false) != 0) { return false; }
    if (wire_.requestFrom(static_cast<uint8_t>(NAU7802_ADDR), static_cast<uint8_t>(1)) != 1) { return false; }
    *val = static_cast<uint8_t>(wire_.read());
    return true;
}

bool Nau7802::setBits(uint8_t reg, uint8_t mask, uint8_t val) {
    uint8_t v = 0U;
    if (!readReg(reg, &v)) { return false; }
    v = static_cast<uint8_t>((v & ~mask) | (val & mask));
    return writeReg(reg, v);
}

bool Nau7802::begin() {
    if (!writeReg(REG_PU_CTRL, PU_RR)) { return false; }
    delay(1);
    if (!writeReg(REG_PU_CTRL, PU_PUD)) { return false; }

    const uint32_t t0 = millis();
    uint8_t pu = 0U;
    do {
        if (!readReg(REG_PU_CTRL, &pu)) { return false; }
        if ((millis() - t0) > POWERUP_TIMEOUT_MS) { return false; }
    } while ((pu & PU_PUR) == 0U);

    bool ok = true;
    ok = ok && setBits(REG_CTRL1, CTRL1_VLDO_MASK, CTRL1_VLDO_3V3);
    ok = ok && setBits(REG_CTRL1, CTRL1_GAIN_MASK, CTRL1_GAIN_128);
    ok = ok && setBits(REG_CTRL2, CTRL2_CRS_MASK, CTRL2_CRS_320);
    ok = ok && writeReg(REG_ADC, ADC_CHPS_OFF);
    ok = ok && setBits(REG_POWER, POWER_PGA_CAP_EN, POWER_PGA_CAP_EN);
    ok = ok && writeReg(REG_PU_CTRL, static_cast<uint8_t>(PU_PUD | PU_PUA | PU_AVDDS));
    if (!ok) { return false; }
    delay(10);

    if (!setBits(REG_CTRL2, CTRL2_CALS, CTRL2_CALS)) { return false; }
    const uint32_t t1 = millis();
    uint8_t c2 = CTRL2_CALS;
    while ((c2 & CTRL2_CALS) != 0U) {
        if (!readReg(REG_CTRL2, &c2)) { return false; }
        if ((millis() - t1) > CAL_TIMEOUT_MS) { return false; }
        delay(1);
    }
    if ((c2 & CTRL2_CAL_ERR) != 0U) { return false; }

    return writeReg(REG_PU_CTRL, static_cast<uint8_t>(PU_PUD | PU_PUA | PU_AVDDS | PU_CS));
}

bool Nau7802::dataReady() {
    uint8_t pu = 0U;
    if (!readReg(REG_PU_CTRL, &pu)) { return false; }
    return (pu & PU_CR) != 0U;
}

bool Nau7802::readRaw(int32_t* counts) {
    wire_.beginTransmission(NAU7802_ADDR);
    wire_.write(REG_ADCO_B2);
    if (wire_.endTransmission(false) != 0) { return false; }
    if (wire_.requestFrom(static_cast<uint8_t>(NAU7802_ADDR), static_cast<uint8_t>(3)) != 3) { return false; }
    uint32_t v = static_cast<uint32_t>(wire_.read()) << 16;
    v |= static_cast<uint32_t>(wire_.read()) << 8;
    v |= static_cast<uint32_t>(wire_.read());
    if ((v & 0x800000U) != 0U) { v |= 0xFF000000U; }
    *counts = static_cast<int32_t>(v);
    return true;
}
