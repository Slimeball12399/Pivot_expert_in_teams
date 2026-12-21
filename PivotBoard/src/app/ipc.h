// Queues between the control core (core 1) and the net task (core 0): samples and events one
// way, server commands the other. Posts never block. No-ops in the bench build.
#pragma once

#include <atomic>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>

#include "app/events.h"
#include "protocol/wire_format.h"

namespace ipc {
// The sample queue (~6 KB) is allocated later by allocSampleQueue(): BLE needs that heap at boot.
void init();
void allocSampleQueue();
bool ready();

QueueHandle_t sampleQueue();
QueueHandle_t commandQueue();
QueueHandle_t eventQueue();

bool postSample(const wire::Sample& s);
bool postEvent(const EventRecord& e);
bool postCommand(const Command& c);

extern std::atomic<bool> g_stream_on;
extern std::atomic<uint8_t> g_mode;
extern std::atomic<uint8_t> g_difficulty;

extern std::atomic<uint8_t> g_op_state;
extern std::atomic<uint16_t> g_fault;
extern std::atomic<uint32_t> g_last_seq;
extern std::atomic<uint8_t> g_conn_state;

struct NetStatus {
    bool present;
    bool secure;
    bool has_creds;
    bool wifi_up;
    bool registered;
    bool stream_on;
    bool key_set;
    bool clock_synced;
    bool time_valid;
    uint8_t mode;
    uint8_t difficulty;
    uint16_t batch_ms;
    int8_t rssi;
    char host[48];
    char last_err[64];
    uint32_t reconnects;
    uint32_t unacked;
    uint32_t ring_cap;
    int64_t last_ack;
    uint32_t udp_pps;
    uint32_t batches;
    uint32_t cmds;
    uint32_t status_replies;
    uint32_t pings;
    uint32_t free_heap;
};
void writeNetStatus(const NetStatus& s);
NetStatus readNetStatus();
}
