#pragma once

#include <stddef.h>
#include <stdint.h>

class ITransport {
public:
    virtual ~ITransport() = default;
    // tls_name: nullptr = plain TCP, else TLS with the certificate checked for this name.
    virtual bool connect(const char* host, uint16_t port, uint32_t timeout_ms, const char* tls_name) = 0;
    virtual bool connected() = 0;
    virtual bool writeAll(const uint8_t* data, size_t len) = 0;
    virtual size_t readSome(uint8_t* buf, size_t max) = 0;
    virtual void close() = 0;
    virtual bool secure() const = 0;
    virtual const char* lastError() const = 0;
};

ITransport& serverTransport();
