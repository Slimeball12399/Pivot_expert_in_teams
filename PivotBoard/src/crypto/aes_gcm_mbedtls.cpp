#include "crypto/aes_gcm.h"

#include <mbedtls/gcm.h>
#include <new>

static_assert(sizeof(mbedtls_gcm_context) <= 512U, "AesGcm storage too small");

namespace {
mbedtls_gcm_context* ctx(uint8_t* s) { return reinterpret_cast<mbedtls_gcm_context*>(s); }
}

AesGcm::AesGcm() { mbedtls_gcm_init(ctx(storage_)); }

AesGcm::~AesGcm() { mbedtls_gcm_free(ctx(storage_)); }

bool AesGcm::setKey(const uint8_t key[kKeyLen]) {
    mbedtls_gcm_free(ctx(storage_));
    mbedtls_gcm_init(ctx(storage_));
    has_key_ = mbedtls_gcm_setkey(ctx(storage_), MBEDTLS_CIPHER_ID_AES, key, kKeyLen * 8U) == 0;
    return has_key_;
}

void AesGcm::clear() {
    mbedtls_gcm_free(ctx(storage_));
    mbedtls_gcm_init(ctx(storage_));
    has_key_ = false;
}

bool AesGcm::encrypt(const uint8_t nonce[kNonceLen], const uint8_t* aad, size_t aad_len, const uint8_t* in, size_t len,
                     uint8_t* out, uint8_t tag_out[kTagLen]) {
    if (!has_key_) { return false; }
    return mbedtls_gcm_crypt_and_tag(ctx(storage_), MBEDTLS_GCM_ENCRYPT, len, nonce, kNonceLen, aad, aad_len, in, out,
                                     kTagLen, tag_out) == 0;
}
