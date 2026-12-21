// Entry point: load config, start the control core and (release) the net task.
#include <Arduino.h>
#include <esp_random.h>
#include <esp_system.h>

#include "build_config.h"
#include "bench/bench.h"
#if !PIVOT_BENCH
#include "app/ipc.h"
#include "net/net_task.h"
#endif
#include "storage/config_store.h"
#include "util/log.h"
#include "version.h"

void setup() {
    Serial.begin(115200);
    LOGI("main", "PIVOT firmware %s (fw %u)", FW_VERSION_STRING, FW_VERSION);

    PivotConfig cfg;
    config_store::load(&cfg);

    // Three quick power-on resets forget Wi-Fi (the counter is cleared after POWER_CYCLE_WINDOW_MS).
    // Not in the bench build: there every flash or serial-monitor open is a power-on reset.
    const bool power_on = (PIVOT_POWER_CYCLE_RESET != 0) && (PIVOT_BENCH == 0) && (esp_reset_reason() == ESP_RST_POWERON);
    const uint32_t boots = power_on ? config_store::bumpBootCounter() : 0U;
    const bool forget_wifi = boots >= POWER_CYCLE_RESET_COUNT;
    if (forget_wifi) {
        LOGW("main", "%u quick power cycles: forgetting Wi-Fi", static_cast<unsigned>(boots));
        config_store::clearBootCounter();
    }

#if PIVOT_BENCH
    bench::start(forget_wifi);
#else
    const uint32_t boot_id = esp_random();
    ipc::init();
    bench_io::start();
    net_task::start(boot_id, forget_wifi);
#endif
}

void loop() {
    vTaskDelete(nullptr);
}
