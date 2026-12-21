// Minimal NAU7802 24-bit ADC driver. No waits in the read path.
#pragma once

#include <Wire.h>
#include <stdint.h>

class Nau7802 {
public:
    explicit Nau7802(TwoWire& wire) : wire_(wire) {}

    bool begin();

    bool dataReady();
    bool readRaw(int32_t* counts);

private:
    bool writeReg(uint8_t reg, uint8_t val);
    bool readReg(uint8_t reg, uint8_t* val);
    bool setBits(uint8_t reg, uint8_t mask, uint8_t val);

    TwoWire& wire_;
};
