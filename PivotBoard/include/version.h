#pragma once

#include <stdint.h>

// Sent in HELLO and STATUS. 0x0200 = wire v2.
constexpr uint16_t FW_VERSION = 0x0200U;
#define FW_VERSION_STRING "0.2.0"
