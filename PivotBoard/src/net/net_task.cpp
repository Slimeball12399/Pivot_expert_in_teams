#include "net/net_task.h"

#include <Arduino.h>
#include <esp_attr.h>
#include <esp_heap_caps.h>
#include <esp_sntp.h>
#include <esp_system.h>
#include <new>
#include <string.h>
#include <time.h>

#include "app/command_handler.h"
#include "app/conn_state_machine.h"
#include "app/ipc.h"
#include "bench/bench.h"
#include "build_config.h"
#include "net/ble_prov.h"
#include "net/clock_sync.h"
#include "net/gateway_client.h"
#include "net/transport.h"
#include "net/udp_live.h"
#include "net/wifi_mgr.h"
#include "storage/config_store.h"
#include "telemetry/packet_codec.h"
#include "telemetry/ring_buffer.h"
#include "util/log.h"

namespace net_task {
namespace {
constexpr const char* TAG = "net";

StaticTask_t g_tcb;
StackType_t g_stack[NET_TASK_STACK];

// Outage ring, allocated once in allocBuffers() after BLE has freed its memory. Never freed.
constexpr size_t kRingBlockSamples = RING_BUFFER_SAMPLES / RING_BUFFER_BLOCKS;
uint8_t* g_ring_blocks[RING_BUFFER_BLOCKS] = {};
alignas(SampleRing) uint8_t g_ring_mem[sizeof(SampleRing)];
alignas(GatewayClient) uint8_t g_gw_mem[sizeof(GatewayClient)];
SampleRing* g_ring_ptr = nullptr;
GatewayClient* g_gw_ptr = nullptr;
CommandHandler g_cmds;
ConnStateMachine g_conn;

// Survives esp_restart() (not power loss): asks the next boot to open BLE.
constexpr uint32_t kProvBootMagic = 0x50524F56U;
RTC_NOINIT_ATTR uint32_t g_prov_boot_request;

uint32_t g_boot_id = 0U;
bool g_prov_boot = false;
bool g_had_creds_at_boot = false;
bool g_boot_counter_cleared = false;
bool g_forget_pending = false;
bool g_secure = NET_SECURE_DEFAULT;
bool g_sntp_started = false;
uint32_t g_wifi_up_ms = 0U;
uint32_t g_udp_last_count = 0U;
uint32_t g_udp_pps = 0U;
uint32_t g_udp_window_ms = 0U;
uint32_t g_ble_retry_at_ms = 0U;

bool registered() { return (g_gw_ptr != nullptr) && g_gw_ptr->registered(); }

bool timeValid() { return time(nullptr) > 1700000000; }

void drainEvents() {
    EventRecord e{};
    while (xQueueReceive(ipc::eventQueue(), &e, 0) == pdTRUE) {
        const bool is_result = (e.len >= (wire::kEventHeaderLen + 6U)) && (e.data[12] == wire::kEvtCmdResult);
        if (is_result) { g_cmds.recordResult(codec::getU32(&e.data[13]), e.data[17] != 0U, e.data[18]); }
        if (g_gw_ptr != nullptr) { g_gw_ptr->sendEvent(e); }
    }
}

void drainSamples() {
    wire::Sample s{};
    if ((g_ring_ptr == nullptr) || (ipc::sampleQueue() == nullptr)) { return; }
    // Recorded while STATE has stream_on (kept while offline); LIVE only while registered.
    const bool streaming = ipc::g_stream_on.load();
    const bool send_udp = registered() && g_gw_ptr->streamOn() && wifi_mgr::up();
    static bool lost_unacked = false;
    uint8_t packed[SampleRing::kSampleBytes];
    while (xQueueReceive(ipc::sampleQueue(), &s, 0) == pdTRUE) {
        if (!streaming) {
            udp_live::add(packed, g_boot_id, false, g_secure);
            continue;
        }
        if (lost_unacked) { s.flags = static_cast<uint16_t>(s.flags | wire::kFlagQueueDropped); }
        codec::packSample(s, packed);
        lost_unacked = g_ring_ptr->push(packed);
        udp_live::add(packed, g_boot_id, send_udp, g_secure);
    }
}

[[noreturn]] void rebootIntoProvisioning(const char* why) {
    LOGW(TAG, "rebooting into BLE provisioning (%s)", why);
    g_prov_boot_request = kProvBootMagic;
    if (g_gw_ptr != nullptr) { g_gw_ptr->disconnect("provisioning"); }
    delay(100);
    esp_restart();
}

bool updateBle(uint32_t now_ms, bool has_creds) {
    const PivotConfig cfg = config_store::get();
    // A provisioning boot clears the STA config, so has_creds reads false
    // there: judge it by the credentials the board booted with.
    const bool booted_provisioned = g_prov_boot && g_had_creds_at_boot && !ble_prov::provisioned();
    const uint32_t window_ms = static_cast<uint32_t>(cfg.ble_boot_window_min) * 60000U;
    if (booted_provisioned && (now_ms >= window_ms)) {
        LOGW(TAG, "provisioning window over without new credentials: normal reboot");
        if (ble_prov::active()) { ble_prov::stop(); }
        delay(100);
        esp_restart();
    }
    BlePolicyInputs bi{};
    bi.has_credentials = has_creds || booted_provisioned;
    bi.wifi_fail_ms = wifi_mgr::failDurationMs(now_ms);
    bi.uptime_ms = now_ms;
    bi.op_state = static_cast<OpState>(ipc::g_op_state.load());
    bi.ble_boot_window_min = cfg.ble_boot_window_min;
    bi.wifi_fail_min = cfg.wifi_fail_min;
    bi.prov_boot = g_prov_boot;
    const bool want = blePolicyWantsOn(bi);

    if (want && !ble_prov::active()) {
        if (!ble_prov::canStart() || (g_ring_ptr != nullptr)) {
            if (!g_prov_boot) { rebootIntoProvisioning(has_creds ? "Wi-Fi failing" : "no credentials"); }
        } else if (static_cast<int32_t>(now_ms - g_ble_retry_at_ms) >= 0) {
            if (!ble_prov::start()) {
                g_ble_retry_at_ms = now_ms + BLE_START_RETRY_MS;
                LOGW(TAG, "BLE provisioning start failed (free heap %u B)",
                     static_cast<unsigned>(heap_caps_get_free_size(MALLOC_CAP_INTERNAL)));
            }
        }
    }
    if (!want && ble_prov::active() && !ble_prov::lingering()) { ble_prov::stop(); }
    ble_prov::tick();
    return want;
}

void logHeap(const char* when) {
    LOGI(TAG, "free internal heap %s: %u B (largest block %u B)", when,
         static_cast<unsigned>(heap_caps_get_free_size(MALLOC_CAP_INTERNAL)),
         static_cast<unsigned>(heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL)));
}

void allocBuffers() {
    ble_prov::releaseMemory();
    ipc::allocSampleQueue();
    for (uint32_t i = 0U; i < RING_BUFFER_BLOCKS; ++i) {
        g_ring_blocks[i] = static_cast<uint8_t*>(
            heap_caps_malloc(kRingBlockSamples * SampleRing::kSampleBytes, MALLOC_CAP_8BIT | MALLOC_CAP_INTERNAL));
        if (g_ring_blocks[i] == nullptr) { LOGE(TAG, "ring block %u allocation failed", static_cast<unsigned>(i)); }
    }
    g_ring_ptr = new (g_ring_mem) SampleRing(g_ring_blocks, RING_BUFFER_BLOCKS, kRingBlockSamples);
    g_gw_ptr = new (g_gw_mem) GatewayClient(serverTransport(), *g_ring_ptr, g_cmds);
    g_gw_ptr->setBootId(g_boot_id);
    LOGI(TAG, "ring buffer: %u samples (%u s)", static_cast<unsigned>(g_ring_ptr->capacity()),
         static_cast<unsigned>(g_ring_ptr->capacity() / SAMPLE_RATE_HZ));
    logHeap("after ring buffer");
    bench_web::begin();
    wifi_mgr::advertiseHttp(80U);
    logHeap("after web server");
}

void updateSntp(bool wifi_up) {
    if (wifi_up && !g_sntp_started) {
        configTime(0, 0, SNTP_SERVER_1, SNTP_SERVER_2);
        g_sntp_started = true;
        LOGI(TAG, "SNTP started (%s)", SNTP_SERVER_1);
    }
}

void publishStatus(bool has_creds, bool wifi_up) {
    ipc::NetStatus st{};
    const PivotConfig cfg = config_store::get();
    st.present = true;
    st.secure = g_secure;
    st.has_creds = has_creds;
    st.wifi_up = wifi_up;
    st.registered = registered();
    st.clock_synced = clock_sync::synced();
    st.time_valid = timeValid();
    st.rssi = wifi_mgr::rssi();
    strncpy(st.host, cfg.server_host, sizeof(st.host) - 1U);
    st.ring_cap = (g_ring_ptr != nullptr) ? static_cast<uint32_t>(g_ring_ptr->capacity()) : 0U;
    st.unacked = (g_ring_ptr != nullptr) ? static_cast<uint32_t>(g_ring_ptr->size()) : 0U;
    st.udp_pps = g_udp_pps;
    st.free_heap = static_cast<uint32_t>(heap_caps_get_free_size(MALLOC_CAP_INTERNAL));
    if (g_gw_ptr != nullptr) {
        st.stream_on = g_gw_ptr->streamOn();
        st.key_set = g_gw_ptr->keySet();
        st.mode = g_gw_ptr->mode();
        st.difficulty = g_gw_ptr->difficulty();
        st.batch_ms = g_gw_ptr->batchIntervalMs();
        st.last_ack = g_gw_ptr->lastAckedSeq();
        st.reconnects = g_gw_ptr->reconnects();
        st.batches = g_gw_ptr->batches();
        st.cmds = g_gw_ptr->cmds();
        st.status_replies = g_gw_ptr->statusReplies();
        st.pings = g_gw_ptr->pings();
        strncpy(st.last_err, g_gw_ptr->lastError(), sizeof(st.last_err) - 1U);
    }
    ipc::writeNetStatus(st);
}

void taskMain(void*) {
    LOGI(TAG, "net task on core %d", xPortGetCoreID());
    logHeap("before Wi-Fi");
    wifi_mgr::begin();
    g_had_creds_at_boot = wifi_mgr::hasCredentials() && config_store::get().hasServerCredentials();
    logHeap("after Wi-Fi");
    udp_live::begin();
    g_secure = config_store::get().net_secure;

    TickType_t last_wake = xTaskGetTickCount();
    uint32_t status_ms = 0U;
    for (;;) {
        vTaskDelayUntil(&last_wake, pdMS_TO_TICKS(NET_TICK_MS));
        const uint32_t now = millis();

        if (!g_boot_counter_cleared && (now > POWER_CYCLE_WINDOW_MS)) {
            config_store::clearBootCounter();
            g_boot_counter_cleared = true;
        }

        wifi_mgr::tick(now);

        if (g_forget_pending) {
            g_forget_pending = false;
            if (g_gw_ptr != nullptr) { g_gw_ptr->disconnect("forget wifi"); }
            wifi_mgr::forget();
            g_conn.forgetCredentials();
        }

        const bool has_creds = wifi_mgr::hasCredentials() && config_store::get().hasServerCredentials();
        const bool want_ble = updateBle(now, has_creds);
        if ((g_ring_ptr == nullptr) && !want_ble && !ble_prov::active()) { allocBuffers(); }

        const bool wifi_up = wifi_mgr::up();
        if (wifi_up && (g_wifi_up_ms == 0U)) { g_wifi_up_ms = now; }
        if (!wifi_up) { g_wifi_up_ms = 0U; }
        updateSntp(wifi_up);

        const bool want_secure = config_store::get().net_secure;
        if (want_secure != g_secure) {
            g_secure = want_secure;
            udp_live::setKey(nullptr);
            if (g_gw_ptr != nullptr) { g_gw_ptr->disconnect(g_secure ? "switching to TLS" : "switching to plain TCP"); }
            LOGI(TAG, "server connection: %s", g_secure ? "secure (TLS + AES-GCM LIVE)" : "plain (TCP + HMAC LIVE)");
        }
        const bool clock_ok = !g_secure || timeValid() || ((g_wifi_up_ms != 0U) && ((now - g_wifi_up_ms) > SNTP_WAIT_MS));

        drainEvents();
        if (g_gw_ptr != nullptr) { g_gw_ptr->tick(now, wifi_up && has_creds && clock_ok); }
        drainSamples();

        if (g_conn.update(ConnInputs{has_creds, ble_prov::active(), wifi_up, registered()})) {
            LOGI(TAG, "conn %s -> %s", connStateName(g_conn.previous()), connStateName(g_conn.state()));
            ipc::g_conn_state.store(static_cast<uint8_t>(g_conn.state()));
        }

        if ((now - g_udp_window_ms) >= 1000U) {
            const uint32_t c = udp_live::packetsSent();
            g_udp_pps = c - g_udp_last_count;
            g_udp_last_count = c;
            g_udp_window_ms = now;
        }
        if ((now - status_ms) >= 200U) {
            status_ms = now;
            publishStatus(has_creds, wifi_up);
        }
    }
}
}

void start(uint32_t boot_id, bool forget_wifi) {
    g_boot_id = boot_id;
    g_forget_pending = forget_wifi;
    g_prov_boot = (esp_reset_reason() == ESP_RST_SW) && (g_prov_boot_request == kProvBootMagic);
    g_prov_boot_request = 0U;
    if (g_prov_boot) { LOGI(TAG, "provisioning boot: BLE opens at once"); }
    (void)xTaskCreateStaticPinnedToCore(taskMain, "net", NET_TASK_STACK, nullptr, NET_TASK_PRIO, g_stack, &g_tcb,
                                        CORE_NET);
}
}
