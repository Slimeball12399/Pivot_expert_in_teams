#include <string.h>
#include <unity.h>

#include "app/event_builder.h"
#include "telemetry/packet_codec.h"
#include "telemetry/ring_buffer.h"

namespace {
constexpr size_t kBlock = 4;
uint8_t b0[kBlock * sizeof(wire::Sample)];
uint8_t b1[kBlock * sizeof(wire::Sample)];
uint8_t b2[kBlock * sizeof(wire::Sample)];
uint8_t* blocks[3] = {b0, b1, b2};

void pushSeq(SampleRing& r, uint32_t seq) {
    wire::Sample s{};
    s.seq = seq;
    uint8_t p[sizeof(wire::Sample)];
    codec::packSample(s, p);
    r.push(p);
}

uint32_t seqOf(const uint8_t* p) { return codec::getU32(&p[8]); }

size_t collect(const SampleRing& r, int64_t after, size_t max, uint32_t* out, uint32_t* last) {
    SampleRing::Span spans[SampleRing::kMaxSpans];
    size_t ns = 0;
    const size_t n = r.peekAfter(after, max, spans, &ns, last);
    size_t k = 0;
    for (size_t i = 0; i < ns; ++i) {
        for (size_t j = 0; j < spans[i].count; ++j) { out[k++] = seqOf(&spans[i].data[j * sizeof(wire::Sample)]); }
    }
    TEST_ASSERT_EQUAL_UINT32(n, k);
    return n;
}
}

void setUp() {}
void tearDown() {}

void test_push_peek_across_blocks() {
    SampleRing r(blocks, 3, kBlock);
    TEST_ASSERT_EQUAL_UINT32(12, r.capacity());
    for (uint32_t s = 0; s < 10; ++s) { pushSeq(r, s); }
    uint32_t seqs[16];
    uint32_t last = 0;
    TEST_ASSERT_EQUAL_UINT32(10, collect(r, -1, 100, seqs, &last));
    for (uint32_t i = 0; i < 10; ++i) { TEST_ASSERT_EQUAL_UINT32(i, seqs[i]); }
    TEST_ASSERT_EQUAL_UINT32(9, last);
    TEST_ASSERT_EQUAL_UINT32(3, collect(r, 6, 100, seqs, &last));
    TEST_ASSERT_EQUAL_UINT32(7, seqs[0]);
    TEST_ASSERT_EQUAL_UINT32(4, collect(r, 1, 4, seqs, &last));
    TEST_ASSERT_EQUAL_UINT32(5, last);
}

void test_overflow_overwrites_oldest_and_wraps() {
    SampleRing r(blocks, 3, kBlock);
    for (uint32_t s = 0; s < 20; ++s) { pushSeq(r, s); }
    TEST_ASSERT_EQUAL_UINT32(12, r.size());
    TEST_ASSERT_EQUAL_UINT32(8, r.oldestSeq());
    TEST_ASSERT_EQUAL_UINT32(19, r.newestSeq());
    TEST_ASSERT_EQUAL_UINT32(8, r.overflows());
    uint32_t seqs[16];
    uint32_t last = 0;
    TEST_ASSERT_EQUAL_UINT32(12, collect(r, -1, 100, seqs, &last));
    for (uint32_t i = 0; i < 12; ++i) { TEST_ASSERT_EQUAL_UINT32(8 + i, seqs[i]); }
}

void test_ack_frees_and_gaps_are_fine() {
    SampleRing r(blocks, 3, kBlock);
    const uint32_t seqs_in[] = {0, 1, 2, 5, 6, 9};
    for (uint32_t s : seqs_in) { pushSeq(r, s); }
    r.ack(5);
    TEST_ASSERT_EQUAL_UINT32(2, r.size());
    TEST_ASSERT_EQUAL_UINT32(6, r.oldestSeq());
    uint32_t seqs[16];
    uint32_t last = 0;
    TEST_ASSERT_EQUAL_UINT32(1, collect(r, 7, 100, seqs, &last));
    TEST_ASSERT_EQUAL_UINT32(9, seqs[0]);
    TEST_ASSERT_EQUAL_UINT32(0, collect(r, 9, 100, seqs, &last));
}

void test_event_layout_matches_python() {
    const EventRecord e = evt::cmdResult(0x0102030405060708ULL, 9, 77, false, wire::kReasonBusy);
    TEST_ASSERT_EQUAL_UINT8(13 + 6, e.len);
    TEST_ASSERT_EQUAL_UINT64(0x0102030405060708ULL, codec::getU64(e.data));
    TEST_ASSERT_EQUAL_UINT32(9, codec::getU32(&e.data[8]));
    TEST_ASSERT_EQUAL_UINT8(wire::kEvtCmdResult, e.data[12]);
    TEST_ASSERT_EQUAL_UINT32(77, codec::getU32(&e.data[13]));
    TEST_ASSERT_EQUAL_UINT8(0, e.data[17]);
    TEST_ASSERT_EQUAL_UINT8(wire::kReasonBusy, e.data[18]);
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_push_peek_across_blocks);
    RUN_TEST(test_overflow_overwrites_oldest_and_wraps);
    RUN_TEST(test_ack_frees_and_gaps_are_fine);
    RUN_TEST(test_event_layout_matches_python);
    return UNITY_END();
}
