// AES-256-GCM for secure-mode UDP LIVE (wire v2). ESP32 only (mbedTLS, hardware AES).
//   nonce (12 B) = device_id u32 | boot_id u32 | counter u32, little-endian
//   AAD          = header (12 B) | counter u32
#pragma once

#include <stddef.h>
#include <stdint.h>

class AesGcm {
public:
    static constexpr size_t kKeyLen = 32U;
    static constexpr size_t kNonceLen = 12U;
    static constexpr size_t kTagLen = 16U;

    AesGcm();
    ~AesGcm();
    AesGcm(const AesGcm&) = delete;
    AesGcm& operator=(const AesGcm&) = delete;

    bool setKey(const uint8_t key[kKeyLen]);
    void clear();
    bool hasKey() const { return has_key_; }
    bool encrypt(const uint8_t nonce[kNonceLen], const uint8_t* aad, size_t aad_len, const uint8_t* in, size_t len,
                 uint8_t* out, uint8_t tag_out[kTagLen]);

private:
    alignas(8) uint8_t storage_[512];
    bool has_key_ = false;
};
