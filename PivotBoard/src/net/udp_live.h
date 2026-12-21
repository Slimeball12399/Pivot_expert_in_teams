// UDP LIVE: 5 samples per datagram while stream_on.
//   secure: header | counter u32 | AES-256-GCM(samples) | tag 16 (STATE's live key)
//   plain:  header | samples | HMAC tag 8 (token)
#pragma once

#include <stdint.h>

#include "build_config.h"
#include "telemetry/ring_buffer.h"

namespace udp_live {
void begin();
void resolve();
void setKey(const uint8_t* key32);
void add(const uint8_t packed[SampleRing::kSampleBytes], uint32_t boot_id, bool send, bool secure);
uint32_t packetsSent();
}
