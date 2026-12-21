#pragma once

#include <string.h>

#include "app/events.h"
#include "protocol/wire_format.h"
#include "telemetry/packet_codec.h"

namespace evt {
inline EventRecord make(uint64_t t_us, uint32_t seq_at, uint8_t code, const uint8_t* args, size_t args_len) {
    EventRecord r{};
    if ((wire::kEventHeaderLen + args_len) > EVENT_MAX_PAYLOAD) { args_len = EVENT_MAX_PAYLOAD - wire::kEventHeaderLen; }
    codec::putU64(&r.data[0], t_us);
    codec::putU32(&r.data[8], seq_at);
    r.data[12] = code;
    if (args_len > 0U) { memcpy(&r.data[wire::kEventHeaderLen], args, args_len); }
    r.len = static_cast<uint8_t>(wire::kEventHeaderLen + args_len);
    return r;
}

inline EventRecord stateChanged(uint64_t t, uint32_t s, uint8_t from, uint8_t to) {
    const uint8_t a[2] = {from, to};
    return make(t, s, wire::kEvtStateChanged, a, sizeof(a));
}

inline EventRecord cmdResult(uint64_t t, uint32_t s, uint32_t cmd_id, bool ok, uint8_t reason) {
    uint8_t a[6];
    codec::putU32(a, cmd_id);
    a[4] = ok ? 1U : 0U;
    a[5] = reason;
    return make(t, s, wire::kEvtCmdResult, a, sizeof(a));
}

inline EventRecord calibrationResult(uint64_t t, uint32_t s, bool ok, uint8_t reason, int16_t roll_off,
                                     int16_t pitch_off) {
    uint8_t a[6];
    a[0] = ok ? 1U : 0U;
    a[1] = reason;
    codec::putU16(&a[2], static_cast<uint16_t>(roll_off));
    codec::putU16(&a[4], static_cast<uint16_t>(pitch_off));
    return make(t, s, wire::kEvtCalibrationResult, a, sizeof(a));
}

inline EventRecord fault(uint64_t t, uint32_t s, uint16_t code) {
    uint8_t a[2];
    codec::putU16(a, code);
    return make(t, s, wire::kEvtFault, a, sizeof(a));
}
}
