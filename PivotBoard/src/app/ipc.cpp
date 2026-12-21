#include "app/ipc.h"

#include <Arduino.h>

#include "build_config.h"

namespace ipc {
namespace {
StaticQueue_t g_sample_q_buf;
uint8_t* g_sample_q_storage = nullptr;
std::atomic<QueueHandle_t> g_sample_q{nullptr};

StaticQueue_t g_cmd_q_buf;
uint8_t g_cmd_q_storage[COMMAND_QUEUE_DEPTH * sizeof(Command)];
QueueHandle_t g_cmd_q = nullptr;

StaticQueue_t g_evt_q_buf;
uint8_t g_evt_q_storage[EVENT_QUEUE_DEPTH * sizeof(EventRecord)];
QueueHandle_t g_evt_q = nullptr;

portMUX_TYPE g_net_mux = portMUX_INITIALIZER_UNLOCKED;
NetStatus g_net = {};
}

std::atomic<bool> g_stream_on{false};
std::atomic<uint8_t> g_mode{wire::kModePassive};
std::atomic<uint8_t> g_difficulty{0U};
std::atomic<uint8_t> g_op_state{static_cast<uint8_t>(OpState::kBoot)};
std::atomic<uint16_t> g_fault{0U};
std::atomic<uint32_t> g_last_seq{0U};
std::atomic<uint8_t> g_conn_state{static_cast<uint8_t>(ConnState::kUnprovisioned)};

void init() {
    g_cmd_q = xQueueCreateStatic(COMMAND_QUEUE_DEPTH, sizeof(Command), g_cmd_q_storage, &g_cmd_q_buf);
    g_evt_q = xQueueCreateStatic(EVENT_QUEUE_DEPTH, sizeof(EventRecord), g_evt_q_storage, &g_evt_q_buf);
}

void allocSampleQueue() {
    if ((g_sample_q.load() != nullptr) || (g_sample_q_storage != nullptr)) { return; }
    g_sample_q_storage = static_cast<uint8_t*>(malloc(SAMPLE_QUEUE_DEPTH * sizeof(wire::Sample)));
    if (g_sample_q_storage != nullptr) {
        g_sample_q.store(xQueueCreateStatic(SAMPLE_QUEUE_DEPTH, sizeof(wire::Sample), g_sample_q_storage, &g_sample_q_buf));
    }
}

bool ready() { return g_sample_q.load() != nullptr; }

QueueHandle_t sampleQueue() { return g_sample_q.load(); }
QueueHandle_t commandQueue() { return g_cmd_q; }
QueueHandle_t eventQueue() { return g_evt_q; }

bool postSample(const wire::Sample& s) {
    const QueueHandle_t q = g_sample_q.load();
    return (q != nullptr) && (xQueueSend(q, &s, 0) == pdTRUE);
}
bool postEvent(const EventRecord& e) { return (g_evt_q != nullptr) && (xQueueSend(g_evt_q, &e, 0) == pdTRUE); }
bool postCommand(const Command& c) {
    return (g_cmd_q != nullptr) && (xQueueSend(g_cmd_q, &c, pdMS_TO_TICKS(5)) == pdTRUE);
}

void writeNetStatus(const NetStatus& s) {
    portENTER_CRITICAL(&g_net_mux);
    g_net = s;
    portEXIT_CRITICAL(&g_net_mux);
}

NetStatus readNetStatus() {
    portENTER_CRITICAL(&g_net_mux);
    const NetStatus s = g_net;
    portEXIT_CRITICAL(&g_net_mux);
    return s;
}
}
