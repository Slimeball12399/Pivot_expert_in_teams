#include "net/transport.h"

#include <Network.h>
#include <NetworkClient.h>
#include <NetworkClientSecure.h>
#include <new>
#include <stdio.h>
#include <string.h>

#include "util/log.h"

namespace {
constexpr const char* TAG = "tls";

class ServerTransport final : public ITransport {
public:
    bool connect(const char* host, uint16_t port, uint32_t timeout_ms, const char* tls_name) override {
        close();
        err_[0] = '\0';
        IPAddress ip;
        if (Network.hostByName(host, ip) != 1) {
            snprintf(err_, sizeof(err_), "DNS: cannot resolve %s", host);
            return false;
        }
        if (tls_name == nullptr) {
            secure_ = false;
            if (plain_.connect(ip, port, static_cast<int32_t>(timeout_ms)) == 0) {
                snprintf(err_, sizeof(err_), "TCP connect to %s:%u failed", host, port);
                return false;
            }
            plain_.setNoDelay(true);
            return true;
        }
        secure_ = true;
        tls_ = new (std::nothrow) NetworkClientSecure();
        if (tls_ == nullptr) {
            snprintf(err_, sizeof(err_), "TLS: out of memory");
            return false;
        }
        tls_->useBuiltinCACertBundle();
        tls_->setHandshakeTimeout((timeout_ms + 999U) / 1000U);
        tls_->setTimeout(timeout_ms);
        const uint32_t t0 = millis();
        if (tls_->connect(ip, port, tls_name, nullptr, nullptr, nullptr) <= 0) {
            char e[48] = "";
            (void)tls_->lastError(e, sizeof(e));
            snprintf(err_, sizeof(err_), "TLS to %s (%s): %s", host, tls_name, e);
            LOGW(TAG, "%s", err_);
            close();
            return false;
        }
        tls_->setNoDelay(true);
        LOGI(TAG, "TLS up to %s:%u as %s in %lu ms", host, port, tls_name, static_cast<unsigned long>(millis() - t0));
        return true;
    }
    bool connected() override { return secure_ ? ((tls_ != nullptr) && (tls_->connected() != 0)) : (plain_.connected() != 0); }
    bool writeAll(const uint8_t* data, size_t len) override {
        NetworkClient& c = client();
        size_t off = 0U;
        while (off < len) {
            const size_t n = c.write(&data[off], len - off);
            if (n == 0U) { return false; }
            off += n;
        }
        return true;
    }
    size_t readSome(uint8_t* buf, size_t max) override {
        if (secure_ && (tls_ == nullptr)) { return 0U; }
        NetworkClient& c = client();
        const int avail = c.available();
        if (avail <= 0) { return 0U; }
        const size_t want = (static_cast<size_t>(avail) < max) ? static_cast<size_t>(avail) : max;
        const int n = c.read(buf, want);
        return (n > 0) ? static_cast<size_t>(n) : 0U;
    }
    void close() override {
        plain_.stop();
        if (tls_ != nullptr) {
            tls_->stop();
            delete tls_;   // frees the TLS session (~40 KB) between connections
            tls_ = nullptr;
        }
    }
    bool secure() const override { return secure_; }
    const char* lastError() const override { return err_; }

private:
    NetworkClient& client() { return secure_ ? static_cast<NetworkClient&>(*tls_) : plain_; }

    NetworkClient plain_;
    NetworkClientSecure* tls_ = nullptr;
    bool secure_ = false;
    char err_[64] = "";
};
}

ITransport& serverTransport() {
    static ServerTransport t;
    return t;
}
