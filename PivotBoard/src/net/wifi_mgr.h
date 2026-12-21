// Wi-Fi station (credentials stored by esp_wifi), power save off, mDNS pivot.local.
#pragma once

#include <stdint.h>

namespace wifi_mgr {
void begin();
void tick(uint32_t now_ms);
bool hasCredentials();
bool up();
uint32_t failDurationMs(uint32_t now_ms);
int8_t rssi();
void forget();
bool powerSaveOn();
void advertiseHttp(uint16_t port);
}
