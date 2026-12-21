// Outage ring of packed samples, in caller-supplied blocks allocated once (no single big block
// needed). Not thread-safe: net task only.
#pragma once

#include <stddef.h>
#include <stdint.h>

#include "protocol/wire_format.h"

class SampleRing {
public:
    static constexpr size_t kSampleBytes = sizeof(wire::Sample);
    static constexpr size_t kMaxBlocks = 8U;
    static constexpr size_t kMaxSpans = kMaxBlocks + 1U;

    struct Span {
        const uint8_t* data;
        size_t count;
    };

    SampleRing(uint8_t* const* blocks, size_t n_blocks, size_t samples_per_block);

    bool push(const uint8_t packed[kSampleBytes]);

    void ack(uint32_t ack_seq);

    size_t peekAfter(int64_t after_seq, size_t max, Span out[kMaxSpans], size_t* n_spans, uint32_t* last_seq) const;

    size_t size() const { return count_; }
    size_t capacity() const { return cap_; }
    bool empty() const { return count_ == 0U; }
    uint32_t oldestSeq() const;
    uint32_t newestSeq() const;
    uint32_t overflows() const { return overflows_; }
    void clear() { head_ = 0U; count_ = 0U; }

private:
    uint8_t* physPtr(size_t phys) const;
    uint32_t seqAt(size_t logical) const;

    uint8_t* blocks_[kMaxBlocks];
    size_t n_blocks_;
    size_t spb_;
    size_t cap_;
    size_t head_;
    size_t count_;
    uint32_t overflows_;
};
