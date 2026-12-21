// NVS store. load() once in setup(); later reads get a mutex-protected copy.
#pragma once

#include "storage/config_schema.h"

namespace config_store {
void load(PivotConfig* out);

PivotConfig get();

void saveCredentials(uint32_t device_id, const char* token, const char* host, uint16_t udp_port,
                     uint16_t tcp_port);
void clearCredentials();
void saveNetSecure(bool on);
void saveLoadCal(const float lc_tare[4], const float lc_scale[4]);
void saveImuLevel(float imu_off_roll, float imu_off_pitch);
void saveWebDebug(bool on);

uint32_t bumpBootCounter();
void clearBootCounter();
}
