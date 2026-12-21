#include "telemetry/packet_codec.h"

#include <string.h>

namespace codec {
void packSample(const wire::Sample& s, uint8_t out[sizeof(wire::Sample)]) {
    putU64(&out[0], s.t_us);
    putU32(&out[8], s.seq);
    putU16(&out[12], static_cast<uint16_t>(s.cop_x));
    putU16(&out[14], static_cast<uint16_t>(s.cop_y));
    putU16(&out[16], static_cast<uint16_t>(s.roll));
    putU16(&out[18], static_cast<uint16_t>(s.pitch));
    putU16(&out[20], static_cast<uint16_t>(s.dist_x));
    putU16(&out[22], static_cast<uint16_t>(s.dist_y));
    out[24] = s.op_state;
    out[25] = s.difficulty;
    putU16(&out[26], s.flags);
}

void unpackSample(const uint8_t in[sizeof(wire::Sample)], wire::Sample* s) {
    s->t_us = getU64(&in[0]);
    s->seq = getU32(&in[8]);
    s->cop_x = static_cast<int16_t>(getU16(&in[12]));
    s->cop_y = static_cast<int16_t>(getU16(&in[14]));
    s->roll = static_cast<int16_t>(getU16(&in[16]));
    s->pitch = static_cast<int16_t>(getU16(&in[18]));
    s->dist_x = static_cast<int16_t>(getU16(&in[20]));
    s->dist_y = static_cast<int16_t>(getU16(&in[22]));
    s->op_state = in[24];
    s->difficulty = in[25];
    s->flags = getU16(&in[26]);
}

void packHeader(const wire::Header& h, uint8_t out[sizeof(wire::Header)]) {
    out[0] = h.version;
    out[1] = h.msg_type;
    putU16(&out[2], h.count);
    putU32(&out[4], h.device_id);
    putU32(&out[8], h.boot_id);
}

void MessageEncoder::begin(const uint8_t* key, size_t key_len, uint8_t msg_type, uint32_t device_id,
                           uint32_t boot_id, uint16_t count, uint8_t hdr_out[sizeof(wire::Header)]) {
    wire::Header h{};
    h.version = wire::kVersion;
    h.msg_type = msg_type;
    h.count = count;
    h.device_id = device_id;
    h.boot_id = boot_id;
    packHeader(h, hdr_out);
    hmac_.begin(key, key_len);
    hmac_.update(hdr_out, sizeof(wire::Header));
}

void MessageEncoder::addSamples(const uint8_t* packed, size_t bytes) { hmac_.update(packed, bytes); }

void MessageEncoder::finish(uint8_t tag_out[wire::kTagLen]) {
    uint8_t digest[HmacSha256::kDigestLen];
    hmac_.finish(digest);
    memcpy(tag_out, digest, wire::kTagLen);
}

size_t encodeMessage(const uint8_t* key, size_t key_len, uint8_t msg_type, uint32_t device_id,
                     uint32_t boot_id, const uint8_t* packed_samples, uint16_t count,
                     uint8_t* out, size_t out_cap) {
    if (count == 0U) { return 0U; }
    const size_t total = wire::messageSize(count);
    if (total > out_cap) { return 0U; }
    const size_t body = static_cast<size_t>(count) * sizeof(wire::Sample);
    MessageEncoder enc;
    enc.begin(key, key_len, msg_type, device_id, boot_id, count, out);
    memcpy(&out[sizeof(wire::Header)], packed_samples, body);
    enc.addSamples(&out[sizeof(wire::Header)], body);
    enc.finish(&out[sizeof(wire::Header) + body]);
    return total;
}

bool verifyMessage(const uint8_t* key, size_t key_len, const uint8_t* buf, size_t len,
                   wire::Header* hdr) {
    if (len < wire::messageSize(1U)) { return false; }
    wire::Header h{};
    h.version = buf[0];
    h.msg_type = buf[1];
    h.count = getU16(&buf[2]);
    h.device_id = getU32(&buf[4]);
    h.boot_id = getU32(&buf[8]);
    if (h.version != wire::kVersion) { return false; }
    if ((h.msg_type != wire::kMsgLive) && (h.msg_type != wire::kMsgBatch)) { return false; }
    if (h.count == 0U) { return false; }
    if (len != wire::messageSize(h.count)) { return false; }
    HmacSha256 mac;
    mac.begin(key, key_len);
    mac.update(buf, len - wire::kTagLen);
    uint8_t digest[HmacSha256::kDigestLen];
    mac.finish(digest);
    if (!constTimeEqual(digest, &buf[len - wire::kTagLen], wire::kTagLen)) { return false; }
    if (hdr != nullptr) { *hdr = h; }
    return true;
}

void frameHeader(uint8_t out[wire::kFrameHeaderLen], uint8_t frame_type, size_t payload_len) {
    putU32(out, static_cast<uint32_t>(1U + payload_len));
    out[4] = frame_type;
}

size_t buildHello(uint8_t out[kHelloFrameLen], const uint8_t nonce[wire::kNonceLen],
                  const wire::HelloFields& f, const uint8_t* key, size_t key_len) {
    constexpr size_t kFields = sizeof(wire::HelloFields);
    frameHeader(out, wire::kFrameHello, kFields + wire::kHmacLen);
    uint8_t* p = &out[wire::kFrameHeaderLen];
    putU32(&p[0], f.device_id);
    putU32(&p[4], f.boot_id);
    putU16(&p[8], f.fw);
    p[10] = f.flags;
    HmacSha256 mac;
    mac.begin(key, key_len);
    mac.update(nonce, wire::kNonceLen);
    mac.update(p, kFields);
    mac.finish(&p[kFields]);
    return kHelloFrameLen;
}

size_t buildPong(uint8_t out[kPongFrameLen], uint64_t t1, uint64_t t2, uint64_t t3) {
    frameHeader(out, wire::kFramePong, sizeof(wire::PongPayload));
    putU64(&out[5], t1);
    putU64(&out[13], t2);
    putU64(&out[21], t3);
    return kPongFrameLen;
}

size_t buildStatus(uint8_t out[kStatusFrameLen], const wire::StatusPayload& st) {
    frameHeader(out, wire::kFrameStatus, sizeof(wire::StatusPayload));
    uint8_t* p = &out[wire::kFrameHeaderLen];
    putU32(&p[0], st.poll_id);
    p[4] = st.op_state;
    putU16(&p[5], st.fault);
    putU32(&p[7], st.uptime_s);
    p[11] = static_cast<uint8_t>(st.rssi_dbm);
    p[12] = st.stream_on;
    putU16(&p[13], st.unacked);
    putU32(&p[15], st.last_acked_seq);
    putU16(&p[19], st.free_heap_kb);
    putU16(&p[21], st.fw);
    return kStatusFrameLen;
}
}
