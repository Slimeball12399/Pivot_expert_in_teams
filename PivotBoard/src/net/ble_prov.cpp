#include "net/ble_prov.h"

#include <ArduinoJson.h>
#include <WiFi.h>
#include <esp_bt.h>
#include <esp_heap_caps.h>
#include <esp_wifi.h>
#include <esp_mac.h>
#include <network_provisioning/manager.h>
#include <network_provisioning/scheme_ble.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "build_config.h"
#include "storage/config_store.h"
#include "util/log.h"

// Without this override initArduino() releases the BT memory at boot and BLE never starts.
extern "C" bool btInUse(void) { return true; }

namespace ble_prov {
namespace {
constexpr const char* TAG = "ble";
bool g_inited = false;
bool g_active = false;
bool g_bt_freed = false;
volatile bool g_provisioned = false;
volatile uint32_t g_success_ms = 0U;
volatile bool g_ended = false;

void onProvEvent(void*, network_prov_cb_event_t event, void*) {
    switch (event) {
        case NETWORK_PROV_START: LOGI(TAG, "provisioning started"); break;
        case NETWORK_PROV_WIFI_CRED_RECV: LOGI(TAG, "Wi-Fi credentials received"); break;
        case NETWORK_PROV_WIFI_CRED_FAIL: LOGW(TAG, "Wi-Fi credentials failed"); break;
        case NETWORK_PROV_WIFI_CRED_SUCCESS:
            LOGI(TAG, "Wi-Fi credentials OK, BLE stays up %u s for the app", static_cast<unsigned>(BLE_PROV_LINGER_MS / 1000U));
            g_success_ms = millis();
            g_provisioned = true;
            break;
        case NETWORK_PROV_END: g_ended = true; break;
        default: break;
    }
}

esp_err_t respond(bool ok, const char* err, uint8_t** outbuf, ssize_t* outlen) {
    char tmp[64];
    const int n = ok ? snprintf(tmp, sizeof(tmp), "{\"ok\":true}")
                     : snprintf(tmp, sizeof(tmp), "{\"ok\":false,\"err\":\"%s\"}", err);
    *outbuf = static_cast<uint8_t*>(malloc(static_cast<size_t>(n)));
    if (*outbuf == nullptr) { return ESP_ERR_NO_MEM; }
    memcpy(*outbuf, tmp, static_cast<size_t>(n));
    *outlen = n;
    return ESP_OK;
}

esp_err_t onPivotConfig(uint32_t, const uint8_t* inbuf, ssize_t inlen, uint8_t** outbuf, ssize_t* outlen, void*) {
    if ((inbuf == nullptr) || (inlen <= 0)) { return respond(false, "empty", outbuf, outlen); }
    JsonDocument doc;
    if (deserializeJson(doc, reinterpret_cast<const char*>(inbuf), static_cast<size_t>(inlen))) {
        return respond(false, "json", outbuf, outlen);
    }
    const uint32_t device_id = doc["device_id"] | 0U;
    const char* token = doc["device_token"] | "";
    const char* host = doc["server_host"] | "";
    const uint16_t udp = doc["udp_port"] | DEFAULT_UDP_PORT;
    const uint16_t tcp = doc["tcp_port"] | DEFAULT_TCP_PORT;
    if ((device_id == 0U) || (strlen(token) == 0U) || (strlen(token) > DEVICE_TOKEN_MAX) ||
        (strlen(host) == 0U) || (strlen(host) > SERVER_HOST_MAX)) {
        return respond(false, "fields", outbuf, outlen);
    }
    config_store::saveCredentials(device_id, token, host, udp, tcp);
    return respond(true, "", outbuf, outlen);
}
}

bool start() {
    if (g_active) { return true; }
    if (g_bt_freed) { return false; }
    const esp_err_t rel = esp_bt_controller_mem_release(ESP_BT_MODE_CLASSIC_BT);
    LOGI(TAG, "Classic BT memory %s", (rel == ESP_OK) ? "released" : "release failed");
    // The manager fails ("sta is connecting") while a connection attempt runs: stop reconnects.
    WiFi.setAutoReconnect(false);
    (void)esp_wifi_disconnect();
    network_prov_mgr_config_t cfg{};
    cfg.scheme = network_prov_scheme_ble;
    cfg.scheme_event_handler = NETWORK_PROV_SCHEME_BLE_EVENT_HANDLER_FREE_BTDM;
    cfg.app_event_handler.event_cb = onProvEvent;
    cfg.app_event_handler.user_data = nullptr;
    if (network_prov_mgr_init(cfg) != ESP_OK) {
        LOGE(TAG, "prov mgr init failed");
        WiFi.setAutoReconnect(true);
        return false;
    }
    g_inited = true;
    // No auto-stop: it would end before the app reads the result. tick() stops it
    // BLE_PROV_LINGER_MS after success instead.
    (void)network_prov_mgr_disable_auto_stop(1000U);
    (void)network_prov_mgr_endpoint_create(BLE_PROV_ENDPOINT);

    uint8_t mac[6] = {0};
    (void)esp_read_mac(mac, ESP_MAC_WIFI_STA);
    char service_name[16];
    snprintf(service_name, sizeof(service_name), "PIVOT_%02X%02X%02X", mac[3], mac[4], mac[5]);

    g_ended = false;
    if (network_prov_mgr_start_provisioning(NETWORK_PROV_SECURITY_1, BLE_PROV_POP, service_name, nullptr) != ESP_OK) {
        LOGE(TAG, "start provisioning failed");
        network_prov_mgr_deinit();
        g_inited = false;
        g_bt_freed = true;
        WiFi.setAutoReconnect(true);
        return false;
    }
    (void)network_prov_mgr_endpoint_register(BLE_PROV_ENDPOINT, onPivotConfig, nullptr);
    g_active = true;
    LOGI(TAG, "BLE provisioning ON as %s (free heap %u B)", service_name,
         static_cast<unsigned>(heap_caps_get_free_size(MALLOC_CAP_INTERNAL)));
    return true;
}

void stop() {
    if (!g_inited) { return; }
    if (g_active) { network_prov_mgr_stop_provisioning(); }
    network_prov_mgr_deinit();
    g_inited = false;
    g_active = false;
    g_bt_freed = true;
    WiFi.setAutoReconnect(true);
    LOGI(TAG, "BLE provisioning OFF, BT memory freed (free heap %u B)",
         static_cast<unsigned>(heap_caps_get_free_size(MALLOC_CAP_INTERNAL)));
}

bool active() { return g_active; }
bool canStart() { return !g_bt_freed; }

void releaseMemory() {
    if (g_bt_freed || g_inited) { return; }
    const esp_err_t err = esp_bt_mem_release(ESP_BT_MODE_BTDM);
    g_bt_freed = true;
    LOGI(TAG, "BT memory %s (free heap %u B)", (err == ESP_OK) ? "released" : "release failed",
         static_cast<unsigned>(heap_caps_get_free_size(MALLOC_CAP_INTERNAL)));
}
bool provisioned() { return g_provisioned; }
bool lingering() { return g_active && g_provisioned && ((millis() - g_success_ms) < BLE_PROV_LINGER_MS); }

void tick() {
    if (g_active && g_provisioned && !lingering()) {
        stop();
        return;
    }
    if (g_ended) {
        g_ended = false;
        stop();
    }
}
}
