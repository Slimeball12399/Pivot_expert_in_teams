#include "net/udp_live.h"

#include <NetworkUdp.h>
#include <WiFi.h>
#include <string.h>

#include "crypto/aes_gcm.h"
#include "storage/config_store.h"
#include "telemetry/packet_codec.h"
#include "util/log.h"

static_assert((LIVE_SAMPLES_PER_PACKET >= 1) && (LIVE_SAMPLES_PER_PACKET <= 40), "LIVE_SAMPLES_PER_PACKET range");

namespace udp_live {
namespace {
constexpr const char* TAG = "udp";
constexpr size_t kBody = LIVE_SAMPLES_PER_PACKET * SampleRing::kSampleBytes;
constexpr size_t kPacketCap = (wire::secureLiveSize(LIVE_SAMPLES_PER_PACKET) > wire::messageSize(LIVE_SAMPLES_PER_PACKET))
                                  ? wire::secureLiveSize(LIVE_SAMPLES_PER_PACKET)
                                  : wire::messageSize(LIVE_SAMPLES_PER_PACKET);
NetworkUDP g_udp;
IPAddress g_ip;
bool g_resolved = false;
uint8_t g_samples[kBody];
uint8_t g_packet[kPacketCap];
uint32_t g_count = 0U;
uint32_t g_sent = 0U;
AesGcm g_gcm;
uint8_t g_key[AesGcm::kKeyLen] = {};
uint32_t g_counter = 0U;

size_t buildSecure(const PivotConfig& cfg, uint32_t boot_id) {
    if (!g_gcm.hasKey()) { return 0U; }
    wire::Header h{wire::kVersion, wire::kMsgLive, static_cast<uint16_t>(LIVE_SAMPLES_PER_PACKET), cfg.device_id, boot_id};
    codec::packHeader(h, g_packet);
    codec::putU32(&g_packet[sizeof(wire::Header)], g_counter);
    const size_t head = sizeof(wire::Header) + wire::kLiveCounterLen;
    uint8_t nonce[AesGcm::kNonceLen];
    codec::putU32(&nonce[0], cfg.device_id);
    codec::putU32(&nonce[4], boot_id);
    codec::putU32(&nonce[8], g_counter);
    if (!g_gcm.encrypt(nonce, g_packet, head, g_samples, kBody, &g_packet[head], &g_packet[head + kBody])) { return 0U; }
    ++g_counter;
    return head + kBody + AesGcm::kTagLen;
}
}

void begin() { (void)g_udp.begin(0); }

void resolve() {
    const PivotConfig cfg = config_store::get();
    g_resolved = (cfg.server_host[0] != '\0') && (WiFi.hostByName(cfg.server_host, g_ip) == 1);
    if (!g_resolved) { LOGW(TAG, "could not resolve %s", cfg.server_host); }
}

void setKey(const uint8_t* key32) {
    if (key32 == nullptr) {
        g_gcm.clear();
        memset(g_key, 0, sizeof(g_key));
        return;
    }
    if (g_gcm.hasKey() && (memcmp(key32, g_key, sizeof(g_key)) == 0)) { return; }
    memcpy(g_key, key32, sizeof(g_key));
    (void)g_gcm.setKey(g_key);
    g_counter = 0U;
}

void add(const uint8_t packed[SampleRing::kSampleBytes], uint32_t boot_id, bool send, bool secure) {
    if (!send) {
        g_count = 0U;
        return;
    }
    memcpy(&g_samples[g_count * SampleRing::kSampleBytes], packed, SampleRing::kSampleBytes);
    ++g_count;
    if (g_count < LIVE_SAMPLES_PER_PACKET) { return; }
    g_count = 0U;
    if (!g_resolved) { return; }

    const PivotConfig cfg = config_store::get();
    size_t len = 0U;
    if (secure) {
        len = buildSecure(cfg, boot_id);
    } else {
        len = codec::encodeMessage(reinterpret_cast<const uint8_t*>(cfg.device_token), strlen(cfg.device_token),
                                   wire::kMsgLive, cfg.device_id, boot_id, g_samples,
                                   static_cast<uint16_t>(LIVE_SAMPLES_PER_PACKET), g_packet, sizeof(g_packet));
    }
    if (len == 0U) { return; }
    if (g_udp.beginPacket(g_ip, cfg.udp_port) == 1) {
        (void)g_udp.write(g_packet, len);
        if (g_udp.endPacket() == 1) { ++g_sent; }
    }
}

uint32_t packetsSent() { return g_sent; }
}
