#include "net/wifi_mgr.h"

#include <ESPmDNS.h>
#include <NetBIOS.h>
#include <WiFi.h>
#include <esp_wifi.h>
#include <string.h>

#include "build_config.h"
#include "net/ble_prov.h"
#include "util/log.h"

namespace wifi_mgr {
namespace {
constexpr const char* TAG = "wifi";
bool g_was_up = false;
uint32_t g_fail_since_ms = 0U;
uint32_t g_last_attempt_ms = 0U;
bool g_mdns_up = false;
uint16_t g_http_port = 0U;

void addHttpService() {
    if (!g_mdns_up || (g_http_port == 0U)) { return; }
    if (MDNS.addService("http", "tcp", g_http_port)) {
        LOGI(TAG, "mDNS: http on :%u", static_cast<unsigned>(g_http_port));
    }
}

bool g_nbns_up = false;

// Restarted on every connect: after a drop the responder did not always announce again.
// NetBIOS too, so Windows finds http://pivot/ where multicast is dropped.
void startMdns() {
    if (g_mdns_up) {
        MDNS.end();
        g_mdns_up = false;
    }
    if (!MDNS.begin(MDNS_HOSTNAME)) {
        LOGW(TAG, "mDNS start failed");
    } else {
        MDNS.setInstanceName("PIVOT board");
        g_mdns_up = true;
        LOGI(TAG, "mDNS: %s.local", MDNS_HOSTNAME);
        addHttpService();
    }
    if (!g_nbns_up) {
        g_nbns_up = NBNS.begin(MDNS_HOSTNAME);
        if (g_nbns_up) { LOGI(TAG, "NetBIOS: %s", MDNS_HOSTNAME); }
    }
}
}

bool hasCredentials() {
    wifi_config_t cfg{};
    if (esp_wifi_get_config(WIFI_IF_STA, &cfg) != ESP_OK) { return false; }
    return cfg.sta.ssid[0] != 0U;
}

void begin() {
    WiFi.setHostname(MDNS_HOSTNAME);
    WiFi.mode(WIFI_STA);
    WiFi.setSleep(false);
    WiFi.setAutoReconnect(true);
    if (hasCredentials()) {
        LOGI(TAG, "connecting with stored credentials");
        WiFi.begin();
    } else {
        LOGI(TAG, "no stored Wi-Fi credentials");
    }
    g_fail_since_ms = millis();
    g_last_attempt_ms = millis();
}

void tick(uint32_t now_ms) {
    const bool is_up = up();
    if (is_up != g_was_up) {
        if (is_up) {
            WiFi.setSleep(false);
            LOGI(TAG, "up, ip=%s rssi=%d", WiFi.localIP().toString().c_str(), WiFi.RSSI());
            startMdns();
        } else {
            LOGW(TAG, "down");
            g_fail_since_ms = now_ms;
        }
        g_was_up = is_up;
    }
    if (!is_up && !ble_prov::active() && hasCredentials() && ((now_ms - g_last_attempt_ms) > WIFI_CONNECT_TIMEOUT_MS)) {
        g_last_attempt_ms = now_ms;
        LOGD(TAG, "retrying");
        WiFi.begin();
    }
}

bool up() { return WiFi.status() == WL_CONNECTED; }

uint32_t failDurationMs(uint32_t now_ms) {
    if (up() || !hasCredentials()) { return 0U; }
    return now_ms - g_fail_since_ms;
}

int8_t rssi() { return up() ? static_cast<int8_t>(WiFi.RSSI()) : static_cast<int8_t>(0); }

void forget() {
    LOGW(TAG, "forgetting Wi-Fi credentials");
    WiFi.disconnect(true, true);
    WiFi.mode(WIFI_STA);
    WiFi.setSleep(false);
    g_fail_since_ms = millis();
}

bool powerSaveOn() { return WiFi.getSleep(); }

void advertiseHttp(uint16_t port) {
    if (g_http_port == port) { return; }
    g_http_port = port;
    addHttpService();
}
}
