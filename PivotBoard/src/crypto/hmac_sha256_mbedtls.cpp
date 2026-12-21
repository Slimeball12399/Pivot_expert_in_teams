#if !defined(PIVOT_NATIVE)

#include "crypto/hmac_sha256.h"

#include <new>
#include <string.h>

#include "mbedtls/md.h"
#include "mbedtls/sha256.h"

namespace {
mbedtls_md_context_t* mdCtx(uint8_t* s) { return reinterpret_cast<mbedtls_md_context_t*>(s); }
mbedtls_sha256_context* shaCtx(uint8_t* s) { return reinterpret_cast<mbedtls_sha256_context*>(s); }
}

static_assert(sizeof(mbedtls_md_context_t) <= 400U, "HmacSha256 storage too small");
static_assert(sizeof(mbedtls_sha256_context) <= 256U, "Sha256 storage too small");

HmacSha256::HmacSha256() {
    mbedtls_md_init(new (storage_) mbedtls_md_context_t);
    (void)mbedtls_md_setup(mdCtx(storage_), mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), 1);
}

HmacSha256::~HmacSha256() { mbedtls_md_free(mdCtx(storage_)); }

void HmacSha256::begin(const uint8_t* key, size_t key_len) {
    (void)mbedtls_md_hmac_starts(mdCtx(storage_), key, key_len);
}

void HmacSha256::update(const uint8_t* data, size_t len) {
    (void)mbedtls_md_hmac_update(mdCtx(storage_), data, len);
}

void HmacSha256::finish(uint8_t out[kDigestLen]) {
    (void)mbedtls_md_hmac_finish(mdCtx(storage_), out);
}

Sha256::Sha256() { mbedtls_sha256_init(new (storage_) mbedtls_sha256_context); }
Sha256::~Sha256() { mbedtls_sha256_free(shaCtx(storage_)); }
void Sha256::begin() { (void)mbedtls_sha256_starts(shaCtx(storage_), 0); }
void Sha256::update(const uint8_t* data, size_t len) { (void)mbedtls_sha256_update(shaCtx(storage_), data, len); }
void Sha256::finish(uint8_t out[kDigestLen]) { (void)mbedtls_sha256_finish(shaCtx(storage_), out); }

#endif
