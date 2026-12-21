#include "telemetry/ring_buffer.h"

#include <string.h>

#include "telemetry/packet_codec.h"

SampleRing::SampleRing(uint8_t* const* blocks, size_t n_blocks, size_t samples_per_block)
    : blocks_{}, n_blocks_(0U), spb_(samples_per_block), cap_(0U), head_(0U), count_(0U), overflows_(0U) {
    for (size_t i = 0U; (i < n_blocks) && (i < kMaxBlocks); ++i) {
        if (blocks[i] == nullptr) { break; }
        blocks_[i] = blocks[i];
        ++n_blocks_;
    }
    cap_ = n_blocks_ * spb_;
}

uint8_t* SampleRing::physPtr(size_t phys) const {
    return &blocks_[phys / spb_][(phys % spb_) * kSampleBytes];
}

uint32_t SampleRing::seqAt(size_t logical) const {
    return codec::getU32(&physPtr((head_ + logical) % cap_)[offsetof(wire::Sample, seq)]);
}

uint32_t SampleRing::oldestSeq() const { return (count_ == 0U) ? 0U : seqAt(0U); }
uint32_t SampleRing::newestSeq() const { return (count_ == 0U) ? 0U : seqAt(count_ - 1U); }

bool SampleRing::push(const uint8_t packed[kSampleBytes]) {
    if (cap_ == 0U) { return true; }
    bool overwrote = false;
    if (count_ == cap_) {
        head_ = (head_ + 1U) % cap_;
        --count_;
        ++overflows_;
        overwrote = true;
    }
    memcpy(physPtr((head_ + count_) % cap_), packed, kSampleBytes);
    ++count_;
    return overwrote;
}

void SampleRing::ack(uint32_t ack_seq) {
    while ((count_ > 0U) && (seqAt(0U) <= ack_seq)) {
        head_ = (head_ + 1U) % cap_;
        --count_;
    }
}

size_t SampleRing::peekAfter(int64_t after_seq, size_t max, Span out[kMaxSpans], size_t* n_spans,
                             uint32_t* last_seq) const {
    *n_spans = 0U;
    if ((count_ == 0U) || (max == 0U)) { return 0U; }

    size_t lo = 0U;
    size_t hi = count_;
    while (lo < hi) {
        const size_t mid = lo + ((hi - lo) / 2U);
        if (static_cast<int64_t>(seqAt(mid)) <= after_seq) { lo = mid + 1U; } else { hi = mid; }
    }
    if (lo >= count_) { return 0U; }

    size_t n = count_ - lo;
    if (n > max) { n = max; }
    size_t left = n;
    size_t phys = (head_ + lo) % cap_;
    while ((left > 0U) && (*n_spans < kMaxSpans)) {
        const size_t in_block = spb_ - (phys % spb_);
        const size_t take = (left < in_block) ? left : in_block;
        out[*n_spans] = Span{physPtr(phys), take};
        ++(*n_spans);
        left -= take;
        phys = (phys + take) % cap_;
    }
    n -= left;
    if (last_seq != nullptr) { *last_seq = seqAt(lo + n - 1U); }
    return n;
}
