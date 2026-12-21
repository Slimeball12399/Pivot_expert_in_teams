#include "protocol/frame_parser.h"

#include <string.h>

#include "telemetry/packet_codec.h"

size_t FrameParser::feed(const uint8_t* data, size_t len, Result* result) {
    size_t consumed = 0U;
    *result = Result::kNeedMore;
    while (consumed < len) {
        if (hdr_used_ < 4U) {
            hdr_[hdr_used_] = data[consumed];
            ++hdr_used_;
            ++consumed;
            if (hdr_used_ == 4U) {
                want_ = codec::getU32(hdr_);
                used_ = 0U;
                if (want_ == 0U) {
                    *result = Result::kError;
                    return consumed;
                }
                skipping_ = (want_ > cap_);
            }
            continue;
        }
        const size_t remaining = want_ - used_;
        const size_t take = ((len - consumed) < remaining) ? (len - consumed) : remaining;
        if (!skipping_) { memcpy(&buf_[used_], &data[consumed], take); }
        used_ += take;
        consumed += take;
        if (used_ == want_) {
            *result = skipping_ ? Result::kError : Result::kFrame;
            return consumed;
        }
    }
    return consumed;
}
