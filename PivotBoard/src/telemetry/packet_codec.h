// Message (header + samples + tag) and TCP frame encoding. Pure logic.
#pragma once

#include <stddef.h>
#include <stdint.h>

#include "crypto/hmac_sha256.h"
#include "protocol/wire_format.h"

namespace codec {
inline void putU16(uint8_t* p, uint16_t v) { p[0] = static_cast<uint8_t>(v); p[1] = static_cast<uint8_t>(v >> 8); }
inline void putU32(uint8_t* p, uint32_t v) { for (uint32_t i = 0U; i < 4U; ++i) { p[i] = static_cast<uint8_t>(v >> (8U * i)); } }
inline void putU64(uint8_t* p, uint64_t v) { for (uint32_t i = 0U; i < 8U; ++i) { p[i] = static_cast<uint8_t>(v >> (8U * i)); } }
inline uint16_t getU16(const uint8_t* p) { return static_cast<uint16_t>(p[0] | (static_cast<uint16_t>(p[1]) << 8)); }
inline uint32_t getU32(const uint8_t* p) {
    uint32_t v = 0U;
    for (uint32_t i = 0U; i < 4U; ++i) { v |= static_cast<uint32_t>(p[i]) << (8U * i); }
    return v;
}
inline uint64_t getU64(const uint8_t* p) {
    uint64_t v = 0U;
    for (uint32_t i = 0U; i < 8U; ++i) { v |= static_cast<uint64_t>(p[i]) << (8U * i); }
    return v;
}

void packSample(const wire::Sample& s, uint8_t out[sizeof(wire::Sample)]);
void unpackSample(const uint8_t in[sizeof(wire::Sample)], wire::Sample* s);

void packHeader(const wire::Header& h, uint8_t out[sizeof(wire::Header)]);

class MessageEncoder {
public:
    void begin(const uint8_t* key, size_t key_len, uint8_t msg_type, uint32_t device_id,
               uint32_t boot_id, uint16_t count, uint8_t hdr_out[sizeof(wire::Header)]);
    void addSamples(const uint8_t* packed, size_t bytes);
    void finish(uint8_t tag_out[wire::kTagLen]);
private:
    HmacSha256 hmac_;
};

size_t encodeMessage(const uint8_t* key, size_t key_len, uint8_t msg_type, uint32_t device_id,
                     uint32_t boot_id, const uint8_t* packed_samples, uint16_t count,
                     uint8_t* out, size_t out_cap);

bool verifyMessage(const uint8_t* key, size_t key_len, const uint8_t* buf, size_t len,
                   wire::Header* hdr);

constexpr size_t kHelloFrameLen = wire::kFrameHeaderLen + sizeof(wire::HelloFields) + wire::kHmacLen;
constexpr size_t kPongFrameLen  = wire::kFrameHeaderLen + sizeof(wire::PongPayload);
constexpr size_t kStatusFrameLen = wire::kFrameHeaderLen + sizeof(wire::StatusPayload);

void frameHeader(uint8_t out[wire::kFrameHeaderLen], uint8_t frame_type, size_t payload_len);

size_t buildHello(uint8_t out[kHelloFrameLen], const uint8_t nonce[wire::kNonceLen],
                  const wire::HelloFields& f, const uint8_t* key, size_t key_len);

size_t buildPong(uint8_t out[kPongFrameLen], uint64_t t1, uint64_t t2, uint64_t t3);

size_t buildStatus(uint8_t out[kStatusFrameLen], const wire::StatusPayload& st);
}
