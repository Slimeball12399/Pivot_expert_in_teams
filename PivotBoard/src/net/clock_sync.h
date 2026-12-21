// Board clock: the epoch comes from the first server PING (t1 - esp_timer_get_time()) and is
// never adjusted. Before that, samples carry FLAG_CLOCK_UNSYNCED.
#pragma once

#include <stdint.h>

namespace clock_sync {
uint64_t monoUs();
uint64_t nowUs();
bool synced();
void onPing(uint64_t t1_server_us, uint64_t mono_at_receive_us);
}
