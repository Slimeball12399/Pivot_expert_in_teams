// Game-server session, wire v2: NONCE -> HELLO -> STATE, then BATCH/ACK, PING/PONG, CMD/EVENT,
// STATUS. TLS or plain TCP. Backoff 0.5 .. 5 s; after (re)registering it resends everything not
// ACKed this boot. Events are sent once, only while registered.
#pragma once

#include <stddef.h>
#include <stdint.h>

#include "app/command_handler.h"
#include "app/events.h"
#include "net/transport.h"
#include "protocol/frame_parser.h"
#include "protocol/wire_format.h"
#include "telemetry/ring_buffer.h"

class GatewayClient {
public:
    GatewayClient(ITransport& t, SampleRing& ring, CommandHandler& cmds);

    void setBootId(uint32_t boot_id) { boot_id_ = boot_id; }
    void tick(uint32_t now_ms, bool can_connect);
    void disconnect(const char* why);
    void sendEvent(const EventRecord& e);

    bool registered() const { return state_ == State::kRegistered; }
    bool streamOn() const { return stream_on_; }
    bool keySet() const { return key_set_; }
    uint8_t mode() const { return mode_; }
    uint8_t difficulty() const { return difficulty_; }
    uint16_t batchIntervalMs() const { return batch_interval_ms_; }
    int64_t lastAckedSeq() const { return last_acked_; }
    uint32_t reconnects() const { return reconnects_; }
    uint32_t batches() const { return batches_; }
    uint32_t cmds() const { return cmds_count_; }
    uint32_t statusReplies() const { return status_replies_; }
    uint32_t pings() const { return pings_; }
    const char* lastError() const { return last_err_; }

private:
    enum class State : uint8_t { kDisconnected, kAwaitNonce, kAwaitState, kRegistered };

    bool connect(uint32_t now_ms);
    void readFrames(uint32_t now_ms);
    void handleFrame(uint32_t now_ms, uint64_t mono_rx_us);
    void onState(const uint8_t* p, size_t len, uint32_t now_ms);
    void onCmd(const uint8_t* p, size_t len);
    void onStatusReq(const uint8_t* p, size_t len);
    void sendBatches();
    bool sendFrame(uint8_t type, const uint8_t* payload, size_t len);
    void setError(const char* why);

    ITransport& t_;
    SampleRing& ring_;
    CommandHandler& cmds_;
    uint8_t rx_buf_[GATEWAY_RX_BUFFER];
    FrameParser parser_;

    State state_ = State::kDisconnected;
    uint32_t boot_id_ = 0U;
    uint32_t retry_at_ms_ = 0U;
    uint32_t backoff_ms_ = RECONNECT_BACKOFF_MIN_MS;
    uint32_t last_rx_ms_ = 0U;
    uint32_t state_since_ms_ = 0U;
    uint32_t last_batch_ms_ = 0U;
    uint32_t reconnects_ = 0U;
    uint32_t batches_ = 0U;
    uint32_t cmds_count_ = 0U;
    uint32_t status_replies_ = 0U;
    uint32_t pings_ = 0U;
    char last_err_[64] = "";

    bool stream_on_ = false;
    bool key_set_ = false;
    uint8_t mode_ = wire::kModePassive;
    uint8_t difficulty_ = 0U;
    uint16_t batch_interval_ms_ = DEFAULT_BATCH_INTERVAL_MS;
    int64_t last_acked_ = -1;
    int64_t last_sent_ = -1;
};
