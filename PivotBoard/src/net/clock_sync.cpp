#include "net/clock_sync.h"

#include <esp_timer.h>
#include <freertos/FreeRTOS.h>

#include "util/log.h"

namespace clock_sync {
namespace {
portMUX_TYPE g_mux = portMUX_INITIALIZER_UNLOCKED;
int64_t g_offset_us = 0;
bool g_synced = false;
}

uint64_t monoUs() { return static_cast<uint64_t>(esp_timer_get_time()); }

uint64_t nowUs() {
    portENTER_CRITICAL(&g_mux);
    const int64_t off = g_offset_us;
    portEXIT_CRITICAL(&g_mux);
    return static_cast<uint64_t>(esp_timer_get_time() + off);
}

bool synced() {
    portENTER_CRITICAL(&g_mux);
    const bool s = g_synced;
    portEXIT_CRITICAL(&g_mux);
    return s;
}

void onPing(uint64_t t1, uint64_t mono_at_receive_us) {
    bool first = false;
    portENTER_CRITICAL(&g_mux);
    if (!g_synced) {
        g_offset_us = static_cast<int64_t>(t1) - static_cast<int64_t>(mono_at_receive_us);
        g_synced = true;
        first = true;
    }
    portEXIT_CRITICAL(&g_mux);
    if (first) { LOGI("clock", "epoch set from first PING"); }
}
}
