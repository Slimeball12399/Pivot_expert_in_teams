// Codec tests: reference bytes from the networking simulator's wire_v2.py.
#include <math.h>
#include <stdio.h>
#include <string.h>
#include <unity.h>

#include "protocol/frame_parser.h"
#include "telemetry/packet_codec.h"
#include "telemetry/sample.h"

namespace {
const char* kKey = "demo-token-1";
constexpr size_t kS = sizeof(wire::Sample);

void fromHex(const char* hex, uint8_t* out, size_t n) {
    for (size_t i = 0; i < n; ++i) {
        unsigned v = 0;
        sscanf(&hex[i * 2], "%2x", &v);
        out[i] = static_cast<uint8_t>(v);
    }
}

const uint8_t* key() { return reinterpret_cast<const uint8_t*>(kKey); }

wire::Sample refSample() {
    wire::Sample s{};
    s.t_us = 1700000000123456ULL;
    s.seq = 42;
    s.cop_x = mmToWire(12.34F);
    s.cop_y = mmToWire(-56.78F);
    s.roll = angleToWire(1.23F);
    s.pitch = angleToWire(-4.56F);
    s.dist_x = mmToWire(7.5F);
    s.dist_y = mmToWire(-3.2F);
    s.op_state = 6;
    s.difficulty = 3;
    s.flags = wire::kFlagSensorFault | 4U | wire::kFlagDisturbance;
    return s;
}
}

void setUp() {}
void tearDown() {}

void test_sample_matches_python() {
    TEST_ASSERT_EQUAL_UINT32(28, kS);
    uint8_t expect[28];
    fromHex("40222018240a06002a0000007b00c8fd7b0038fe4b00e0ff06031500", expect, 28);
    uint8_t packed[28];
    codec::packSample(refSample(), packed);
    TEST_ASSERT_EQUAL_HEX8_ARRAY(expect, packed, 28);
}

void test_live_message_matches_python() {
    uint8_t expect[48];
    fromHex("0201010001000000efbeadde40222018240a06002a0000007b00c8fd7b0038fe4b00e0ff060315002be1c9f79fa8a6f3", expect, 48);
    uint8_t packed[28];
    codec::packSample(refSample(), packed);
    uint8_t out[64];
    const size_t n = codec::encodeMessage(key(), strlen(kKey), wire::kMsgLive, 1, 0xDEADBEEF, packed, 1, out, sizeof(out));
    TEST_ASSERT_EQUAL_UINT32(48, n);
    TEST_ASSERT_EQUAL_HEX8_ARRAY(expect, out, 48);
}

void test_hello_matches_python() {
    uint8_t expect[48];
    fromHex("2c0000000201000000efbeadde000202e300c3956e8a8a6aa3c91672a1319c86e6193f54039ba538b2132884f9531070", expect, 48);
    uint8_t nonce[16];
    for (int i = 0; i < 16; ++i) { nonce[i] = static_cast<uint8_t>(i); }
    wire::HelloFields f{1, 0xDEADBEEF, 0x0200, wire::kHelloFlagBench};
    uint8_t out[codec::kHelloFrameLen];
    TEST_ASSERT_EQUAL_UINT32(48, codec::buildHello(out, nonce, f, key(), strlen(kKey)));
    TEST_ASSERT_EQUAL_HEX8_ARRAY(expect, out, 48);
}

void test_status_matches_python() {
    uint8_t expect[28];
    fromHex("180000000b070000000600007b000000c9010a002900000096000002", expect, 28);
    wire::StatusPayload st{7, 6, 0, 123, -55, 1, 10, 41, 150, 0x0200};
    uint8_t out[codec::kStatusFrameLen];
    TEST_ASSERT_EQUAL_UINT32(28, codec::buildStatus(out, st));
    TEST_ASSERT_EQUAL_HEX8_ARRAY(expect, out, 28);
}

void test_packed_struct_equals_serialised() {
    const wire::Sample s = refSample();
    uint8_t packed[28];
    codec::packSample(s, packed);
    TEST_ASSERT_EQUAL_HEX8_ARRAY(reinterpret_cast<const uint8_t*>(&s), packed, 28);
    wire::Sample back{};
    codec::unpackSample(packed, &back);
    TEST_ASSERT_EQUAL_MEMORY(&s, &back, sizeof(s));
}

void test_angle_rounding_half_even_and_clamp() {
    TEST_ASSERT_EQUAL_INT16(12, angleToWire(0.125F));
    TEST_ASSERT_EQUAL_INT16(38, angleToWire(0.375F));
    TEST_ASSERT_EQUAL_INT16(-12, angleToWire(-0.125F));
    TEST_ASSERT_EQUAL_INT16(32767, angleToWire(1000.0F));
    TEST_ASSERT_EQUAL_INT16(-32768, angleToWire(-1000.0F));
    TEST_ASSERT_EQUAL_INT16(0, angleToWire(NAN));
}

void test_multi_sample_batch_verifies_and_tamper_fails() {
    uint8_t samples[5 * kS];
    for (uint32_t i = 0; i < 5; ++i) {
        wire::Sample s = refSample();
        s.seq = i;
        codec::packSample(s, &samples[i * kS]);
    }
    uint8_t out[wire::messageSize(5)];
    const size_t n = codec::encodeMessage(key(), strlen(kKey), wire::kMsgBatch, 7, 99, samples, 5, out, sizeof(out));
    TEST_ASSERT_EQUAL_UINT32(12 + 5 * 28 + 8, n);
    wire::Header h{};
    TEST_ASSERT_TRUE(codec::verifyMessage(key(), strlen(kKey), out, n, &h));
    TEST_ASSERT_EQUAL_UINT16(5, h.count);
    TEST_ASSERT_EQUAL_UINT32(7, h.device_id);
    out[20] ^= 1U;
    TEST_ASSERT_FALSE(codec::verifyMessage(key(), strlen(kKey), out, n, &h));
}

void test_streaming_encoder_equals_one_shot() {
    uint8_t samples[3 * kS];
    for (uint32_t i = 0; i < 3; ++i) {
        wire::Sample s = refSample();
        s.seq = 100 + i;
        codec::packSample(s, &samples[i * kS]);
    }
    uint8_t one[wire::messageSize(3)];
    codec::encodeMessage(key(), strlen(kKey), wire::kMsgBatch, 1, 2, samples, 3, one, sizeof(one));
    uint8_t hdr[12];
    uint8_t tag[8];
    codec::MessageEncoder enc;
    enc.begin(key(), strlen(kKey), wire::kMsgBatch, 1, 2, 3, hdr);
    enc.addSamples(samples, kS);
    enc.addSamples(&samples[kS], 2 * kS);
    enc.finish(tag);
    TEST_ASSERT_EQUAL_HEX8_ARRAY(one, hdr, 12);
    TEST_ASSERT_EQUAL_HEX8_ARRAY(&one[12 + 3 * kS], tag, 8);
}

void test_frame_parser_split_and_back_to_back() {
    const uint8_t bytes[] = {6, 0, 0, 0, 3, 1, 0xD0, 0x07, 100, 0,
                             9, 0, 0, 0, 6, 1, 2, 3, 4, 5, 6, 7, 8};
    uint8_t buf[64];
    FrameParser p(buf, sizeof(buf));
    FrameParser::Result r = FrameParser::Result::kNeedMore;
    size_t off = 0;
    while (r != FrameParser::Result::kFrame) { off += p.feed(&bytes[off], 1, &r); }
    TEST_ASSERT_EQUAL_UINT8(3, p.type());
    TEST_ASSERT_EQUAL_UINT32(5, p.payloadLen());
    TEST_ASSERT_EQUAL_UINT16(2000, codec::getU16(&p.payload()[1]));
    p.reset();
    off += p.feed(&bytes[off], sizeof(bytes) - off, &r);
    TEST_ASSERT_TRUE(r == FrameParser::Result::kFrame);
    TEST_ASSERT_EQUAL_UINT8(6, p.type());
    TEST_ASSERT_EQUAL_UINT64(0x0807060504030201ULL, codec::getU64(p.payload()));
    TEST_ASSERT_EQUAL_UINT32(sizeof(bytes), off);
}

void test_frame_parser_rejects_oversize_and_zero() {
    uint8_t buf[8];
    FrameParser p(buf, sizeof(buf));
    FrameParser::Result r = FrameParser::Result::kNeedMore;
    uint8_t big[24] = {20, 0, 0, 0};
    p.feed(big, sizeof(big), &r);
    TEST_ASSERT_TRUE(r == FrameParser::Result::kError);
    p.reset();
    const uint8_t zero[] = {0, 0, 0, 0};
    p.feed(zero, sizeof(zero), &r);
    TEST_ASSERT_TRUE(r == FrameParser::Result::kError);
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_sample_matches_python);
    RUN_TEST(test_live_message_matches_python);
    RUN_TEST(test_hello_matches_python);
    RUN_TEST(test_status_matches_python);
    RUN_TEST(test_packed_struct_equals_serialised);
    RUN_TEST(test_angle_rounding_half_even_and_clamp);
    RUN_TEST(test_multi_sample_batch_verifies_and_tamper_fails);
    RUN_TEST(test_streaming_encoder_equals_one_shot);
    RUN_TEST(test_frame_parser_split_and_back_to_back);
    RUN_TEST(test_frame_parser_rejects_oversize_and_zero);
    return UNITY_END();
}
