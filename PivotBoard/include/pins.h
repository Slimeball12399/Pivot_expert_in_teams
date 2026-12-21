// GPIO map (ESP32-WROOM-32), as wired. -1 = not connected. Wiring: docs/hardware_bringup.md.
#pragma once

#include <stdint.h>

#include "build_config.h"

namespace pins {
// I2C: TCA9548A mux (0x70), the four NAU7802s and the BNO08x behind it.
constexpr int8_t kI2cSda = 21;
constexpr int8_t kI2cScl = 22;

// E-stop: a switch in the actuator supply, not read. With a pin: NC switch to GND, pull-up.
constexpr int8_t kEstop = -1;
constexpr bool   kEstopActiveHigh = true;

#if ACT_DRIVER == ACT_DRIVER_DFR0601
// DFR0601: PWM = duty, INA / INB = direction (1/0 "+", 0/1 "-", 0/0 brake).
// Channels are swapped relative to the KiCad sheet.
constexpr int8_t kAct1Pwm  = 26;
constexpr int8_t kAct1InA  = 5;
// GPIO4 must not also be tied to GND (the KiCad sheet draws it there).
constexpr int8_t kAct1InB  = 4;
constexpr int8_t kAct1EncA = 34;   // M1 ENC_A. Input-only, NO internal pull-up
constexpr int8_t kAct1EncB = 35;

constexpr int8_t kAct2Pwm  = 25;
constexpr int8_t kAct2InA  = 18;
constexpr int8_t kAct2InB  = 19;
constexpr int8_t kAct2EncA = 32;
constexpr int8_t kAct2EncB = 33;

#else
constexpr int8_t kAct1Rpwm = 25;
constexpr int8_t kAct1Lpwm = 26;
constexpr int8_t kAct1En   = 27;
constexpr int8_t kAct1EncA = 18;
constexpr int8_t kAct1EncB = 19;

constexpr int8_t kAct2Rpwm = 32;
constexpr int8_t kAct2Lpwm = 33;
constexpr int8_t kAct2En   = 14;
constexpr int8_t kAct2EncA = 34;
constexpr int8_t kAct2EncB = 35;
#endif

constexpr int8_t kImuInt = -1;
}
