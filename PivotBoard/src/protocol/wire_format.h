// Wire format v2, byte for byte the networking simulator's wire_v2.py. Little-endian, packed.
#pragma once

#include <stddef.h>
#include <stdint.h>

namespace wire {
constexpr uint8_t  kVersion  = 2U;
constexpr uint8_t  kMsgLive  = 1U;
constexpr uint8_t  kMsgBatch = 2U;
constexpr size_t   kTagLen   = 8U;
constexpr size_t   kGcmTagLen = 16U;
constexpr size_t   kLiveKeyLen = 32U;
constexpr size_t   kNonceLen = 16U;
constexpr size_t   kHmacLen  = 32U;

#pragma pack(push, 1)
struct Header {
    uint8_t  version;
    uint8_t  msg_type;
    uint16_t count;
    uint32_t device_id;
    uint32_t boot_id;
};

struct Sample {
    uint64_t t_us;         // board clock, µs since Unix epoch (set from the first PING)
    uint32_t seq;
    int16_t  cop_x;        // 0.1 mm, CoP from the board centre, x = right, BEFORE disturbance
    int16_t  cop_y;        // 0.1 mm, y = front
    int16_t  roll;         // 0.01 deg, + = right side down
    int16_t  pitch;        // 0.01 deg, + = front down
    int16_t  dist_x;       // 0.1 mm, disturbance vector (0 when passive)
    int16_t  dist_y;
    uint8_t  op_state;
    uint8_t  difficulty;
    uint16_t flags;
};
#pragma pack(pop)

static_assert(sizeof(Header) == 12U, "header must be 12 B");
static_assert(sizeof(Sample) == 28U, "sample must be 28 B");
static_assert(offsetof(Sample, seq) == 8U, "seq offset");

constexpr size_t messageSize(size_t count) { return sizeof(Header) + (count * sizeof(Sample)) + kTagLen; }
constexpr size_t kLiveCounterLen = 4U;
constexpr size_t secureLiveSize(size_t count) {
    return sizeof(Header) + kLiveCounterLen + (count * sizeof(Sample)) + kGcmTagLen;
}

enum SampleFlag : uint16_t {
    kFlagSensorFault   = 1U << 0,
    kFlagCellSaturated = 1U << 1,
    kFlagClockUnsynced = 1U << 2,
    kFlagQueueDropped  = 1U << 3,
    kFlagDisturbance   = 1U << 4,
    kFlagCalibrating   = 1U << 5,
};

enum Mode : uint8_t { kModePassive = 0U, kModeActive = 1U };

// ---------------------------------------------------------------- TCP frames
// Every frame: u32 length | u8 frame_type | payload, length = 1 + len(payload).
enum FrameType : uint8_t {
    kFrameNonce     = 1U,
    kFrameHello     = 2U,
    kFrameState     = 3U,
    kFrameBatch     = 4U,
    kFrameAck       = 5U,
    kFramePing      = 6U,
    kFramePong      = 7U,
    kFrameCmd       = 8U,
    kFrameEvent     = 9U,
    kFrameStatusReq = 10U,
    kFrameStatus    = 11U,
};

constexpr size_t   kFrameHeaderLen = 5U;
constexpr size_t   kMaxRxServerFrame = 600U;
constexpr uint8_t  kHelloFlagWifiPowerSave = 1U << 0;
constexpr uint8_t  kHelloFlagBench = 1U << 1;

#pragma pack(push, 1)
struct HelloFields {
    uint32_t device_id;
    uint32_t boot_id;
    uint16_t fw;
    uint8_t  flags;
};
struct StatePayload {
    uint8_t  stream_on;
    uint16_t batch_interval_ms;
    uint16_t sample_rate_hz;
    uint8_t  mode;
    uint8_t  difficulty;
    uint8_t  live_key[kLiveKeyLen];
};
struct AckPayload {
    uint32_t boot_id;
    uint32_t seq;
};
struct PongPayload {
    uint64_t t1;
    uint64_t t2;
    uint64_t t3;
};
struct StatusPayload {
    uint32_t poll_id;
    uint8_t  op_state;
    uint16_t fault;
    uint32_t uptime_s;
    int8_t   rssi_dbm;
    uint8_t  stream_on;
    uint16_t unacked;
    uint32_t last_acked_seq;
    uint16_t free_heap_kb;
    uint16_t fw;
};
#pragma pack(pop)
static_assert(sizeof(HelloFields) == 11U, "hello fields");
static_assert(sizeof(StatePayload) == 39U, "state");
static_assert(sizeof(AckPayload) == 8U, "ack");
static_assert(sizeof(PongPayload) == 24U, "pong");
static_assert(sizeof(StatusPayload) == 23U, "status");

enum CmdCode : uint8_t {
    kCmdCalibrate  = 2U,
    kCmdClearFault = 7U,
};
constexpr size_t kCmdHeadLen = 5U;

enum EventCode : uint8_t {
    kEvtStateChanged      = 1U,
    kEvtCmdResult         = 2U,
    kEvtCalibrationResult = 3U,
    kEvtFault             = 4U,
};

constexpr size_t kEventHeaderLen = 13U;

enum CmdReason : uint8_t {
    kReasonOk             = 0U,
    kReasonInvalidState   = 1U,
    kReasonBadArgs        = 2U,
    kReasonUnknownCmd     = 3U,
    kReasonBusy           = 4U,
    kReasonNotImplemented = 5U,
    kReasonFailed         = 6U,
};

// Difficulty -> max offset per load cell, fraction of body weight (board-side choice).
constexpr float kDifficultyMaxBw[6] = {0.0F, 0.08F, 0.16F, 0.24F, 0.32F, 0.40F};
}
