// Bench build, core 0: Wi-Fi + BLE provisioning (only the Wi-Fi credentials count), then the
// web server once BLE has released its memory. No game server.
#include <Arduino.h>
#include <esp_attr.h>
#include <esp_system.h>

#include "app/conn_state_machine.h"
#include "bench/bench.h"
#include "build_config.h"
#include "net/ble_prov.h"
#include "net/wifi_mgr.h"
#include "storage/config_store.h"
#include "util/log.h"

namespace bench {
namespace {
constexpr const char* TAG = "bench_net";
constexpr uint32_t kProvBootMagic = 0x50524F56U;
RTC_NOINIT_ATTR uint32_t g_prov_boot_request;

StaticTask_t g_tcb;
StackType_t g_stack[NET_TASK_STACK];
bool g_prov_boot = false;
bool g_had_creds_at_boot = false;
bool g_forget_pending = false;
bool g_web_up = false;
bool g_boot_counter_cleared = false;
uint32_t g_ble_retry_at_ms = 0U;

[[noreturn]] void rebootIntoProvisioning(const char* why) {
    LOGW(TAG, "rebooting into BLE provisioning (%s)", why);
    g_prov_boot_request = kProvBootMagic;
    delay(100);
    esp_restart();
}

bool updateBle(uint32_t now_ms, bool has_creds) {
    const PivotConfig cfg = config_store::get();
    const bool booted_provisioned = g_prov_boot && g_had_creds_at_boot && !ble_prov::provisioned();
    const uint32_t window_ms = static_cast<uint32_t>(cfg.ble_boot_window_min) * 60000U;
    if (booted_provisioned && (now_ms >= window_ms)) {
        LOGW(TAG, "provisioning window over without new credentials: normal reboot");
        if (ble_prov::active()) { ble_prov::stop(); }
        delay(100);
        esp_restart();
    }
    BlePolicyInputs bi{};
    bi.has_credentials = has_creds || booted_provisioned;
    bi.wifi_fail_ms = wifi_mgr::failDurationMs(now_ms);
    bi.uptime_ms = now_ms;
    bi.op_state = OpState::kIdle;
    bi.ble_boot_window_min = cfg.ble_boot_window_min;
    bi.wifi_fail_min = cfg.wifi_fail_min;
    bi.prov_boot = g_prov_boot;
    const bool want = blePolicyWantsOn(bi);

    if (want && !ble_prov::active()) {
        if (!ble_prov::canStart() || g_web_up) {
            if (!g_prov_boot) { rebootIntoProvisioning(has_creds ? "Wi-Fi failing" : "no credentials"); }
        } else if (static_cast<int32_t>(now_ms - g_ble_retry_at_ms) >= 0) {
            if (!ble_prov::start()) { g_ble_retry_at_ms = now_ms + BLE_START_RETRY_MS; }
        }
    }
    if (!want && ble_prov::active() && !ble_prov::lingering()) { ble_prov::stop(); }
    ble_prov::tick();
    return want;
}

void taskMain(void*) {
    wifi_mgr::begin();
    g_had_creds_at_boot = wifi_mgr::hasCredentials();
    TickType_t last_wake = xTaskGetTickCount();
    for (;;) {
        vTaskDelayUntil(&last_wake, pdMS_TO_TICKS(NET_TICK_MS));
        const uint32_t now = millis();
        if (!g_boot_counter_cleared && (now > POWER_CYCLE_WINDOW_MS)) {
            config_store::clearBootCounter();
            g_boot_counter_cleared = true;
        }
        wifi_mgr::tick(now);
        if (g_forget_pending) {
            g_forget_pending = false;
            wifi_mgr::forget();
        }
        const bool want_ble = updateBle(now, wifi_mgr::hasCredentials());
        if (!g_web_up && !want_ble && !ble_prov::active()) {
            ble_prov::releaseMemory();
            bench_web::begin();
            wifi_mgr::advertiseHttp(80U);
            g_web_up = true;
        }
    }
}
}

void start(bool forget_wifi) {
    g_forget_pending = forget_wifi;
    g_prov_boot = (esp_reset_reason() == ESP_RST_SW) && (g_prov_boot_request == kProvBootMagic);
    g_prov_boot_request = 0U;
    bench_io::start();
    (void)xTaskCreateStaticPinnedToCore(taskMain, "bench_net", NET_TASK_STACK, nullptr, NET_TASK_PRIO, g_stack, &g_tcb,
                                        CORE_NET);
    LOGI(TAG, "bench build: page at http://%s.local once Wi-Fi is up", MDNS_HOSTNAME);
}
}
