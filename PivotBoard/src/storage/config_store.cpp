#include "storage/config_store.h"

#include <Preferences.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>

#include "util/log.h"

namespace config_store {
namespace {
constexpr const char* TAG = "cfg";

PivotConfig g_cfg;
SemaphoreHandle_t g_mtx = nullptr;
StaticSemaphore_t g_mtx_buf;

struct Lock {
    Lock() { xSemaphoreTake(g_mtx, portMAX_DELAY); }
    ~Lock() { xSemaphoreGive(g_mtx); }
};

void readCredentials(Preferences& p, PivotConfig* c) {
    c->device_id = p.getUInt("device_id", 0U);
    (void)p.getString("device_token", c->device_token, sizeof(c->device_token));
    (void)p.getString("server_host", c->server_host, sizeof(c->server_host));
    c->udp_port = p.getUShort("udp_port", DEFAULT_UDP_PORT);
    c->tcp_port = p.getUShort("tcp_port", DEFAULT_TCP_PORT);
}

void readRest(Preferences& p, PivotConfig* c) {
    // Tare / scale saved under another channel mapping belong to other cells: keep the defaults.
    if (p.getUChar("lc_cal_v", 0U) == LC_CAL_VERSION) {
        if (p.getBytesLength("lc_tare") == sizeof(c->lc_tare)) { (void)p.getBytes("lc_tare", c->lc_tare, sizeof(c->lc_tare)); }
        if (p.getBytesLength("lc_scale") == sizeof(c->lc_scale)) { (void)p.getBytes("lc_scale", c->lc_scale, sizeof(c->lc_scale)); }
    }
    c->imu_off_roll = p.getFloat("imu_off_roll", 0.0F);
    c->imu_off_pitch = p.getFloat("imu_off_pitch", 0.0F);
    c->ble_boot_window_min = p.getUShort("ble_boot_min", c->ble_boot_window_min);
    c->wifi_fail_min = p.getUShort("wifi_fail_min", c->wifi_fail_min);
    c->web_debug = p.getBool("web_debug", c->web_debug) || (PIVOT_WEB_DEBUG_FORCED != 0);
    c->net_secure = p.getBool("net_secure", c->net_secure);
}
}

void load(PivotConfig* out) {
    if (g_mtx == nullptr) { g_mtx = xSemaphoreCreateMutexStatic(&g_mtx_buf); }
    Lock l;
    configDefaults(&g_cfg);
    Preferences p;
    if (!p.begin(NVS_NAMESPACE, false)) {
        LOGE(TAG, "NVS open failed, using defaults");
        *out = g_cfg;
        return;
    }
    readCredentials(p, &g_cfg);
    const uint16_t ver = p.getUShort("schema_ver", 0U);
    if (ver == CONFIG_SCHEMA_VERSION) {
        readRest(p, &g_cfg);
    } else {
        LOGW(TAG, "schema %u != %u: resetting non-credential config", ver, CONFIG_SCHEMA_VERSION);
        (void)p.remove("lc_tare");
        (void)p.remove("lc_scale");
        (void)p.remove("imu_off_roll");
        (void)p.remove("imu_off_pitch");
        (void)p.remove("sweep_cal");
        (void)p.remove("disrupt_prof");
        (void)p.remove("ble_boot_min");
        (void)p.remove("wifi_fail_min");
        (void)p.remove("web_debug");
        (void)p.putUShort("schema_ver", CONFIG_SCHEMA_VERSION);
    }
    p.end();
    LOGI(TAG, "loaded: device_id=%u host=%s udp=%u tcp=%u token=%s", (unsigned)g_cfg.device_id,
         g_cfg.server_host, g_cfg.udp_port, g_cfg.tcp_port, (g_cfg.device_token[0] != '\0') ? "<set>" : "<none>");
    *out = g_cfg;
}

PivotConfig get() {
    Lock l;
    return g_cfg;
}

void saveCredentials(uint32_t device_id, const char* token, const char* host, uint16_t udp_port, uint16_t tcp_port) {
    Lock l;
    Preferences p;
    if (!p.begin(NVS_NAMESPACE, false)) { return; }
    (void)p.putUInt("device_id", device_id);
    (void)p.putString("device_token", token);
    (void)p.putString("server_host", host);
    (void)p.putUShort("udp_port", udp_port);
    (void)p.putUShort("tcp_port", tcp_port);
    p.end();
    g_cfg.device_id = device_id;
    strncpy(g_cfg.device_token, token, DEVICE_TOKEN_MAX);
    g_cfg.device_token[DEVICE_TOKEN_MAX] = '\0';
    strncpy(g_cfg.server_host, host, SERVER_HOST_MAX);
    g_cfg.server_host[SERVER_HOST_MAX] = '\0';
    g_cfg.udp_port = udp_port;
    g_cfg.tcp_port = tcp_port;
    LOGI(TAG, "credentials saved for device %u", (unsigned)device_id);
}

void clearCredentials() {
    Lock l;
    Preferences p;
    if (!p.begin(NVS_NAMESPACE, false)) { return; }
    (void)p.remove("device_id");
    (void)p.remove("device_token");
    (void)p.remove("server_host");
    p.end();
    g_cfg.device_id = 0U;
    g_cfg.device_token[0] = '\0';
    g_cfg.server_host[0] = '\0';
}

void saveLoadCal(const float lc_tare[4], const float lc_scale[4]) {
    Lock l;
    Preferences p;
    if (!p.begin(NVS_NAMESPACE, false)) { return; }
    (void)p.putBytes("lc_tare", lc_tare, sizeof(g_cfg.lc_tare));
    (void)p.putBytes("lc_scale", lc_scale, sizeof(g_cfg.lc_scale));
    (void)p.putUChar("lc_cal_v", LC_CAL_VERSION);
    p.end();
    memcpy(g_cfg.lc_tare, lc_tare, sizeof(g_cfg.lc_tare));
    memcpy(g_cfg.lc_scale, lc_scale, sizeof(g_cfg.lc_scale));
}

void saveImuLevel(float imu_off_roll, float imu_off_pitch) {
    Lock l;
    Preferences p;
    if (!p.begin(NVS_NAMESPACE, false)) { return; }
    (void)p.putFloat("imu_off_roll", imu_off_roll);
    (void)p.putFloat("imu_off_pitch", imu_off_pitch);
    p.end();
    g_cfg.imu_off_roll = imu_off_roll;
    g_cfg.imu_off_pitch = imu_off_pitch;
}

void saveNetSecure(bool on) {
    Lock l;
    Preferences p;
    if (!p.begin(NVS_NAMESPACE, false)) { return; }
    (void)p.putBool("net_secure", on);
    p.end();
    g_cfg.net_secure = on;
}

void saveWebDebug(bool on) {
    Lock l;
    Preferences p;
    if (!p.begin(NVS_NAMESPACE, false)) { return; }
    (void)p.putBool("web_debug", on);
    p.end();
    g_cfg.web_debug = on || (PIVOT_WEB_DEBUG_FORCED != 0);
}

uint32_t bumpBootCounter() {
    Lock l;
    Preferences p;
    if (!p.begin(NVS_NAMESPACE, false)) { return 0U; }
    const uint32_t n = p.getUInt("boot_counter", 0U) + 1U;
    (void)p.putUInt("boot_counter", n);
    p.end();
    return n;
}

void clearBootCounter() {
    Lock l;
    Preferences p;
    if (!p.begin(NVS_NAMESPACE, false)) { return; }
    (void)p.putUInt("boot_counter", 0U);
    p.end();
}
}
