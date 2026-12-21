#include "net/gateway_client.h"

#include <Arduino.h>
#include <esp_heap_caps.h>
#include <string.h>

#include "app/event_builder.h"
#include "app/ipc.h"
#include "net/clock_sync.h"
#include "net/udp_live.h"
#include "net/wifi_mgr.h"
#include "storage/config_store.h"
#include "telemetry/packet_codec.h"
#include "util/log.h"
#include "version.h"

namespace {
constexpr const char* TAG = "gw";
}

GatewayClient::GatewayClient(ITransport& t, SampleRing& ring, CommandHandler& cmds)
    : t_(t), ring_(ring), cmds_(cmds), parser_(rx_buf_, sizeof(rx_buf_)) {}

void GatewayClient::setError(const char* why) {
    strncpy(last_err_, why, sizeof(last_err_) - 1U);
    last_err_[sizeof(last_err_) - 1U] = '\0';
}

void GatewayClient::disconnect(const char* why) {
    if (state_ != State::kDisconnected) {
        LOGW(TAG, "disconnect: %s (retry in %u ms)", why, static_cast<unsigned>(backoff_ms_));
        setError(why);
    }
    t_.close();
    state_ = State::kDisconnected;
    parser_.reset();
    retry_at_ms_ = millis() + backoff_ms_;
    backoff_ms_ = (backoff_ms_ * 2U > RECONNECT_BACKOFF_MAX_MS) ? RECONNECT_BACKOFF_MAX_MS : (backoff_ms_ * 2U);
}

bool GatewayClient::sendFrame(uint8_t type, const uint8_t* payload, size_t len) {
    uint8_t hdr[wire::kFrameHeaderLen];
    codec::frameHeader(hdr, type, len);
    if (!t_.writeAll(hdr, sizeof(hdr))) { return false; }
    if ((len > 0U) && !t_.writeAll(payload, len)) { return false; }
    return true;
}

bool GatewayClient::connect(uint32_t now_ms) {
    const PivotConfig cfg = config_store::get();
    if (!cfg.hasServerCredentials()) { return false; }
    const bool secure = cfg.net_secure;
    LOGI(TAG, "connecting to %s:%u (%s)", cfg.server_host, cfg.tcp_port, secure ? "TLS" : "plain TCP");
    if (!t_.connect(cfg.server_host, cfg.tcp_port, GATEWAY_CONNECT_TIMEOUT_MS, secure ? TLS_SERVER_NAME : nullptr)) {
        setError(t_.lastError());
        LOGW(TAG, "connect failed: %s (retry in %u ms)", t_.lastError(), static_cast<unsigned>(backoff_ms_));
        state_ = State::kDisconnected;
        retry_at_ms_ = millis() + backoff_ms_;
        backoff_ms_ = (backoff_ms_ * 2U > RECONNECT_BACKOFF_MAX_MS) ? RECONNECT_BACKOFF_MAX_MS : (backoff_ms_ * 2U);
        return false;
    }
    ++reconnects_;
    parser_.reset();
    state_ = State::kAwaitNonce;
    state_since_ms_ = millis();
    last_rx_ms_ = millis();
    (void)now_ms;
    return true;
}

void GatewayClient::tick(uint32_t now_ms, bool can_connect) {
    if (!can_connect) {
        if (state_ != State::kDisconnected) { disconnect("Wi-Fi down"); }
        return;
    }
    if (state_ == State::kDisconnected) {
        if (static_cast<int32_t>(now_ms - retry_at_ms_) >= 0) { (void)connect(now_ms); }
        return;
    }
    if (!t_.connected()) {
        disconnect("closed by the server");
        return;
    }

    readFrames(now_ms);
    if (state_ == State::kDisconnected) { return; }

    if ((state_ != State::kRegistered) && ((now_ms - state_since_ms_) > GATEWAY_HELLO_TIMEOUT_MS)) {
        disconnect((state_ == State::kAwaitNonce) ? "no NONCE within 10 s" : "no STATE within 10 s");
        return;
    }
    if ((now_ms - last_rx_ms_) > GATEWAY_IDLE_TIMEOUT_MS) {
        disconnect("server silent 15 s");
        return;
    }
    if ((state_ == State::kRegistered) && ((now_ms - last_batch_ms_) >= batch_interval_ms_)) {
        last_batch_ms_ = now_ms;
        sendBatches();
    }
}

void GatewayClient::readFrames(uint32_t now_ms) {
    uint8_t chunk[256];
    for (;;) {
        const size_t n = t_.readSome(chunk, sizeof(chunk));
        if (n == 0U) { return; }
        const uint64_t mono_rx = clock_sync::monoUs();
        last_rx_ms_ = now_ms;
        size_t off = 0U;
        while (off < n) {
            FrameParser::Result r = FrameParser::Result::kNeedMore;
            off += parser_.feed(&chunk[off], n - off, &r);
            if (r == FrameParser::Result::kFrame) {
                handleFrame(now_ms, mono_rx);
                parser_.reset();
                if (state_ == State::kDisconnected) { return; }
            } else if (r == FrameParser::Result::kError) {
                disconnect("bad frame (or bigger than 600 B)");
                return;
            } else {
            }
        }
    }
}

void GatewayClient::handleFrame(uint32_t now_ms, uint64_t mono_rx_us) {
    const uint8_t type = parser_.type();
    const uint8_t* p = parser_.payload();
    const size_t len = parser_.payloadLen();

    switch (type) {
        case wire::kFrameNonce: {
            if ((state_ != State::kAwaitNonce) || (len != wire::kNonceLen)) { disconnect("expected NONCE"); return; }
            const PivotConfig cfg = config_store::get();
            wire::HelloFields f{};
            f.device_id = cfg.device_id;
            f.boot_id = boot_id_;
            f.fw = FW_VERSION;
            f.flags = static_cast<uint8_t>((wifi_mgr::powerSaveOn() ? wire::kHelloFlagWifiPowerSave : 0U) |
                                           (t_.secure() ? 0U : wire::kHelloFlagBench));
            uint8_t frame[codec::kHelloFrameLen];
            (void)codec::buildHello(frame, p, f, reinterpret_cast<const uint8_t*>(cfg.device_token),
                                    strlen(cfg.device_token));
            if (!t_.writeAll(frame, sizeof(frame))) { disconnect("HELLO write"); return; }
            state_ = State::kAwaitState;
            state_since_ms_ = now_ms;
            LOGI(TAG, "HELLO sent (boot %08lx, %s); %u samples to resend", static_cast<unsigned long>(boot_id_),
                 t_.secure() ? "TLS" : "plain", static_cast<unsigned>(ring_.size()));
            break;
        }
        case wire::kFrameState:
            if (state_ == State::kAwaitNonce) { disconnect("STATE before HELLO"); return; }
            onState(p, len, now_ms);
            break;
        case wire::kFrameAck: {
            if (len != sizeof(wire::AckPayload)) { return; }
            const uint32_t boot = codec::getU32(p);
            const uint32_t seq = codec::getU32(&p[4]);
            if ((boot == boot_id_) && (static_cast<int64_t>(seq) > last_acked_)) {
                last_acked_ = seq;
                ring_.ack(seq);
            }
            break;
        }
        case wire::kFramePing: {
            if (len != 8U) { return; }
            const uint64_t t1 = codec::getU64(p);
            clock_sync::onPing(t1, mono_rx_us);
            const uint64_t t2 = clock_sync::nowUs() - (clock_sync::monoUs() - mono_rx_us);
            uint8_t frame[codec::kPongFrameLen];
            const uint64_t t3 = clock_sync::nowUs();
            (void)codec::buildPong(frame, t1, t2, t3);
            if (!t_.writeAll(frame, sizeof(frame))) { disconnect("PONG write"); return; }
            ++pings_;
            break;
        }
        case wire::kFrameCmd:
            onCmd(p, len);
            break;
        case wire::kFrameStatusReq:
            onStatusReq(p, len);
            break;
        default:
            LOGD(TAG, "ignoring frame type %u", type);
            break;
    }
}

void GatewayClient::onState(const uint8_t* p, size_t len, uint32_t now_ms) {
    if (len != sizeof(wire::StatePayload)) { disconnect("STATE must be 39 bytes"); return; }
    const bool on = p[0] != 0U;
    uint16_t interval = codec::getU16(&p[1]);
    const uint16_t rate = codec::getU16(&p[3]);
    const uint8_t mode = (p[5] == wire::kModeActive) ? wire::kModeActive : wire::kModePassive;
    const uint8_t diff = ((p[6] >= 1U) && (p[6] <= 5U)) ? p[6] : 0U;
    const uint8_t* key = &p[7];
    bool key_zero = true;
    for (size_t i = 0U; i < wire::kLiveKeyLen; ++i) { key_zero = key_zero && (key[i] == 0U); }
    if (t_.secure()) {
        if (key_zero) { disconnect("secure mode needs a live key in STATE"); return; }
        udp_live::setKey(key);
        key_set_ = true;
    }
    if (interval == 0U) { interval = DEFAULT_BATCH_INTERVAL_MS; }
    if ((rate != 0U) && (rate != SAMPLE_RATE_HZ)) {
        LOGW(TAG, "STATE asks %u Hz; board runs a fixed %u Hz", rate, static_cast<unsigned>(SAMPLE_RATE_HZ));
    }
    const bool changed = (on != stream_on_) || (mode != mode_) || (diff != difficulty_);
    stream_on_ = on;
    mode_ = mode;
    difficulty_ = diff;
    batch_interval_ms_ = interval;
    ipc::g_mode.store(mode);
    ipc::g_difficulty.store(diff);
    ipc::g_stream_on.store(on);
    if ((state_ != State::kRegistered) || changed) {
        LOGI(TAG, "STATE stream_%s, %s, difficulty %u, batch %u ms%s", on ? "on" : "off",
             (mode == wire::kModeActive) ? "active" : "passive", diff, interval, t_.secure() ? ", live key set" : "");
    }
    if (state_ != State::kRegistered) {
        state_ = State::kRegistered;
        backoff_ms_ = RECONNECT_BACKOFF_MIN_MS;
        last_err_[0] = '\0';
        last_sent_ = last_acked_;
        last_batch_ms_ = now_ms - batch_interval_ms_;
        udp_live::resolve();
    }
}

void GatewayClient::onCmd(const uint8_t* p, size_t len) {
    if (state_ != State::kRegistered) { return; }
    Command c{};
    bool ok = false;
    uint8_t reason = 0U;
    const CmdParse r = cmds_.onFrame(p, len, &c, &ok, &reason);
    ++cmds_count_;
    if (r == CmdParse::kMalformed) {
        disconnect("short CMD");
        return;
    }
    if (r == CmdParse::kNew) {
        if (!ipc::postCommand(c)) {
            cmds_.recordResult(c.cmd_id, false, wire::kReasonBusy);
            sendEvent(evt::cmdResult(clock_sync::nowUs(), ipc::g_last_seq.load(), c.cmd_id, false, wire::kReasonBusy));
        }
    } else if (r == CmdParse::kDuplicateDone) {
        LOGI(TAG, "CMD id %lu repeated: answering from the dedup table", static_cast<unsigned long>(codec::getU32(p)));
        sendEvent(evt::cmdResult(clock_sync::nowUs(), ipc::g_last_seq.load(), codec::getU32(p), ok, reason));
    } else {
    }
}

void GatewayClient::onStatusReq(const uint8_t* p, size_t len) {
    if (len != 4U) { return; }
    wire::StatusPayload st{};
    st.poll_id = codec::getU32(p);
    st.op_state = ipc::g_op_state.load();
    st.fault = ipc::g_fault.load();
    st.uptime_s = millis() / 1000U;
    st.rssi_dbm = wifi_mgr::rssi();
    st.stream_on = stream_on_ ? 1U : 0U;
    st.unacked = static_cast<uint16_t>((ring_.size() > 0xFFFFU) ? 0xFFFFU : ring_.size());
    st.last_acked_seq = (last_acked_ < 0) ? 0U : static_cast<uint32_t>(last_acked_);
    const size_t heap_kb = heap_caps_get_free_size(MALLOC_CAP_INTERNAL) / 1024U;
    st.free_heap_kb = static_cast<uint16_t>((heap_kb > 0xFFFFU) ? 0xFFFFU : heap_kb);
    st.fw = FW_VERSION;
    uint8_t frame[codec::kStatusFrameLen];
    (void)codec::buildStatus(frame, st);
    if (!t_.writeAll(frame, sizeof(frame))) { disconnect("STATUS write"); return; }
    ++status_replies_;
}

void GatewayClient::sendEvent(const EventRecord& e) {
    if (state_ != State::kRegistered) { return; }
    if (!sendFrame(wire::kFrameEvent, e.data, e.len)) { disconnect("EVENT write"); }
}

void GatewayClient::sendBatches() {
    const PivotConfig cfg = config_store::get();
    const uint8_t* key = reinterpret_cast<const uint8_t*>(cfg.device_token);
    const size_t key_len = strlen(cfg.device_token);
    for (;;) {
        SampleRing::Span spans[SampleRing::kMaxSpans];
        size_t n_spans = 0U;
        uint32_t last = 0U;
        const size_t n = ring_.peekAfter(last_sent_, MAX_BATCH_SAMPLES, spans, &n_spans, &last);
        if (n == 0U) { return; }

        uint8_t fh[wire::kFrameHeaderLen];
        codec::frameHeader(fh, wire::kFrameBatch, wire::messageSize(n));
        uint8_t hdr[sizeof(wire::Header)];
        codec::MessageEncoder enc;
        enc.begin(key, key_len, wire::kMsgBatch, cfg.device_id, boot_id_, static_cast<uint16_t>(n), hdr);
        bool ok = t_.writeAll(fh, sizeof(fh)) && t_.writeAll(hdr, sizeof(hdr));
        for (size_t i = 0U; ok && (i < n_spans); ++i) {
            const size_t bytes = spans[i].count * SampleRing::kSampleBytes;
            enc.addSamples(spans[i].data, bytes);
            ok = t_.writeAll(spans[i].data, bytes);
        }
        uint8_t tag[wire::kTagLen];
        enc.finish(tag);
        ok = ok && t_.writeAll(tag, sizeof(tag));
        if (!ok) { disconnect("BATCH write"); return; }
        last_sent_ = last;
        ++batches_;
        if (n < MAX_BATCH_SAMPLES) { return; }
    }
}
