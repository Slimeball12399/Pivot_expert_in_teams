// Network task (release), core 0, 10 ms: connectivity + BLE policy, SNTP, gateway client,
// ring buffer + UDP LIVE, events, and the web server once BLE has released its memory.
#pragma once

#include <stdint.h>

namespace net_task {
void start(uint32_t boot_id, bool forget_wifi);
}
