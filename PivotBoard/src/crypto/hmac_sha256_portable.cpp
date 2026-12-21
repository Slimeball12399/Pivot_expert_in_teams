// Portable SHA-256 / HMAC-SHA256 for host tests (FIPS 180-4, RFC 2104).
#if defined(PIVOT_NATIVE)

#include "crypto/hmac_sha256.h"

#include <new>
#include <string.h>

namespace {
struct ShaState {
    uint32_t h[8];
    uint64_t total;
    uint8_t  buf[64];
    size_t   used;
};

constexpr uint32_t K[64] = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};

inline uint32_t rotr(uint32_t x, uint32_t n) { return (x >> n) | (x << (32U - n)); }

void shaBlock(ShaState* s, const uint8_t* p) {
    uint32_t w[64];
    for (uint32_t i = 0U; i < 16U; ++i) {
        w[i] = (static_cast<uint32_t>(p[i * 4U]) << 24) | (static_cast<uint32_t>(p[i * 4U + 1U]) << 16) |
               (static_cast<uint32_t>(p[i * 4U + 2U]) << 8) | static_cast<uint32_t>(p[i * 4U + 3U]);
    }
    for (uint32_t i = 16U; i < 64U; ++i) {
        const uint32_t s0 = rotr(w[i - 15U], 7U) ^ rotr(w[i - 15U], 18U) ^ (w[i - 15U] >> 3);
        const uint32_t s1 = rotr(w[i - 2U], 17U) ^ rotr(w[i - 2U], 19U) ^ (w[i - 2U] >> 10);
        w[i] = w[i - 16U] + s0 + w[i - 7U] + s1;
    }
    uint32_t a = s->h[0], b = s->h[1], c = s->h[2], d = s->h[3];
    uint32_t e = s->h[4], f = s->h[5], g = s->h[6], h = s->h[7];
    for (uint32_t i = 0U; i < 64U; ++i) {
        const uint32_t S1 = rotr(e, 6U) ^ rotr(e, 11U) ^ rotr(e, 25U);
        const uint32_t ch = (e & f) ^ ((~e) & g);
        const uint32_t t1 = h + S1 + ch + K[i] + w[i];
        const uint32_t S0 = rotr(a, 2U) ^ rotr(a, 13U) ^ rotr(a, 22U);
        const uint32_t mj = (a & b) ^ (a & c) ^ (b & c);
        const uint32_t t2 = S0 + mj;
        h = g; g = f; f = e; e = d + t1; d = c; c = b; b = a; a = t1 + t2;
    }
    s->h[0] += a; s->h[1] += b; s->h[2] += c; s->h[3] += d;
    s->h[4] += e; s->h[5] += f; s->h[6] += g; s->h[7] += h;
}

void shaInit(ShaState* s) {
    static constexpr uint32_t H0[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                                       0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    memcpy(s->h, H0, sizeof(H0));
    s->total = 0U;
    s->used = 0U;
}

void shaUpdate(ShaState* s, const uint8_t* data, size_t len) {
    s->total += len;
    while (len > 0U) {
        const size_t take = ((64U - s->used) < len) ? (64U - s->used) : len;
        memcpy(&s->buf[s->used], data, take);
        s->used += take;
        data += take;
        len -= take;
        if (s->used == 64U) { shaBlock(s, s->buf); s->used = 0U; }
    }
}

void shaFinish(ShaState* s, uint8_t out[32]) {
    const uint64_t bits = s->total * 8U;
    const uint8_t pad80 = 0x80U;
    const uint8_t zero = 0U;
    shaUpdate(s, &pad80, 1U);
    while (s->used != 56U) { shaUpdate(s, &zero, 1U); }
    uint8_t lenbe[8];
    for (uint32_t i = 0U; i < 8U; ++i) { lenbe[i] = static_cast<uint8_t>(bits >> (56U - (8U * i))); }
    shaUpdate(s, lenbe, 8U);
    for (uint32_t i = 0U; i < 8U; ++i) {
        out[i * 4U] = static_cast<uint8_t>(s->h[i] >> 24);
        out[i * 4U + 1U] = static_cast<uint8_t>(s->h[i] >> 16);
        out[i * 4U + 2U] = static_cast<uint8_t>(s->h[i] >> 8);
        out[i * 4U + 3U] = static_cast<uint8_t>(s->h[i]);
    }
}

struct HmacState {
    ShaState inner;
    uint8_t  okey[64];
};
}

static_assert(sizeof(HmacState) <= 400U, "storage");
static_assert(sizeof(ShaState) <= 256U, "storage");

HmacSha256::HmacSha256() { new (storage_) HmacState(); }
HmacSha256::~HmacSha256() {}

void HmacSha256::begin(const uint8_t* key, size_t key_len) {
    HmacState* st = reinterpret_cast<HmacState*>(storage_);
    uint8_t k[64] = {0};
    if (key_len > 64U) {
        ShaState t;
        shaInit(&t);
        shaUpdate(&t, key, key_len);
        shaFinish(&t, k);
    } else {
        memcpy(k, key, key_len);
    }
    uint8_t ikey[64];
    for (uint32_t i = 0U; i < 64U; ++i) {
        ikey[i] = static_cast<uint8_t>(k[i] ^ 0x36U);
        st->okey[i] = static_cast<uint8_t>(k[i] ^ 0x5cU);
    }
    shaInit(&st->inner);
    shaUpdate(&st->inner, ikey, 64U);
}

void HmacSha256::update(const uint8_t* data, size_t len) {
    shaUpdate(&reinterpret_cast<HmacState*>(storage_)->inner, data, len);
}

void HmacSha256::finish(uint8_t out[kDigestLen]) {
    HmacState* st = reinterpret_cast<HmacState*>(storage_);
    uint8_t ih[32];
    shaFinish(&st->inner, ih);
    ShaState o;
    shaInit(&o);
    shaUpdate(&o, st->okey, 64U);
    shaUpdate(&o, ih, 32U);
    shaFinish(&o, out);
}

Sha256::Sha256() { new (storage_) ShaState(); }
Sha256::~Sha256() {}
void Sha256::begin() { shaInit(reinterpret_cast<ShaState*>(storage_)); }
void Sha256::update(const uint8_t* data, size_t len) { shaUpdate(reinterpret_cast<ShaState*>(storage_), data, len); }
void Sha256::finish(uint8_t out[kDigestLen]) { shaFinish(reinterpret_cast<ShaState*>(storage_), out); }

#endif
