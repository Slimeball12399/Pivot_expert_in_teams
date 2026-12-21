// NVS config, namespace "pivot", unencrypted.
#pragma once

#include <stdint.h>
#include <string.h>

#include "build_config.h"

constexpr uint16_t CONFIG_SCHEMA_VERSION = 1U;
constexpr const char* NVS_NAMESPACE = "pivot";
constexpr size_t DEVICE_TOKEN_MAX = 64U;
constexpr size_t SERVER_HOST_MAX = 64U;

struct PivotConfig {
    uint16_t schema_ver;

    uint32_t device_id;
    char device_token[DEVICE_TOKEN_MAX + 1U];  // HMAC key; never logged, never sent
    char server_host[SERVER_HOST_MAX + 1U];
    uint16_t udp_port;
    uint16_t tcp_port;

    float lc_tare[4];
    float lc_scale[4];
    float imu_off_roll;
    float imu_off_pitch;

    uint16_t ble_boot_window_min;
    uint16_t wifi_fail_min;
    bool web_debug;
    bool net_secure;

    bool hasServerCredentials() const {
        return (device_id != 0U) && (device_token[0] != '\0') && (server_host[0] != '\0');
    }
};

inline void configDefaultsNonCredential(PivotConfig* c) {
    c->schema_ver = CONFIG_SCHEMA_VERSION;
    for (int i = 0; i < 4; ++i) {
        c->lc_tare[i] = DEFAULT_LC_TARE[i];
        c->lc_scale[i] = DEFAULT_LC_SCALE[i];
    }
    c->imu_off_roll = 0.0F;
    c->imu_off_pitch = 0.0F;
    c->ble_boot_window_min = 5U;
    c->wifi_fail_min = 3U;
    c->web_debug = (PIVOT_WEB_DEBUG_FORCED != 0);
    c->net_secure = NET_SECURE_DEFAULT;
}

inline void configDefaults(PivotConfig* c) {
    memset(c, 0, sizeof(*c));
    configDefaultsNonCredential(c);
    c->udp_port = DEFAULT_UDP_PORT;
    c->tcp_port = DEFAULT_TCP_PORT;
}
