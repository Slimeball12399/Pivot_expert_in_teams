// Connectivity state machine and BLE policy. Pure logic, used by the net task.
#pragma once

#include <stdint.h>

#include "app/events.h"

struct ConnInputs {
    bool has_credentials;
    bool ble_active;
    bool wifi_up;
    bool registered;
};

class ConnStateMachine {
public:
    bool update(const ConnInputs& in);
    ConnState state() const { return state_; }
    ConnState previous() const { return prev_; }
    void forgetCredentials() { ever_online_ = false; }

private:
    ConnState state_ = ConnState::kUnprovisioned;
    ConnState prev_ = ConnState::kUnprovisioned;
    bool ever_online_ = false;
};

struct BlePolicyInputs {
    bool has_credentials;
    uint32_t wifi_fail_ms;
    uint32_t uptime_ms;
    OpState op_state;
    uint16_t ble_boot_window_min;
    uint16_t wifi_fail_min;
    bool prov_boot;
};

// BLE on: no credentials, Wi-Fi failing N min, or within M min of a provisioning boot.
// Never in CALIBRATING / PASSIVE / ACTIVE (nor READY, PAUSED, OTA).
bool blePolicyWantsOn(const BlePolicyInputs& in);
