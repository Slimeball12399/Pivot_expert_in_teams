#include "app/conn_state_machine.h"

const char* connStateName(ConnState s) {
    switch (s) {
        case ConnState::kUnprovisioned: return "UNPROVISIONED";
        case ConnState::kProvisioning: return "PROVISIONING";
        case ConnState::kWifiConnecting: return "WIFI_CONNECTING";
        case ConnState::kRegistering: return "REGISTERING";
        case ConnState::kOnline: return "ONLINE";
        case ConnState::kOffline: return "OFFLINE";
        default: return "?";
    }
}

bool ConnStateMachine::update(const ConnInputs& in) {
    ConnState next;
    if (!in.has_credentials) {
        next = in.ble_active ? ConnState::kProvisioning : ConnState::kUnprovisioned;
    } else if (in.wifi_up && in.registered) {
        next = ConnState::kOnline;
        ever_online_ = true;
    } else if (ever_online_) {
        next = ConnState::kOffline;
    } else if (!in.wifi_up) {
        next = ConnState::kWifiConnecting;
    } else {
        next = ConnState::kRegistering;
    }
    if (next == state_) { return false; }
    prev_ = state_;
    state_ = next;
    return true;
}

bool blePolicyWantsOn(const BlePolicyInputs& in) {
    switch (in.op_state) {
        case OpState::kCalibrating:
        case OpState::kReady:
        case OpState::kPassive:
        case OpState::kActive:
        case OpState::kPaused:
        case OpState::kOtaUpdating:
            return false;
        default:
            break;
    }
    if (!in.has_credentials) { return true; }
    const uint32_t window_ms = static_cast<uint32_t>(in.ble_boot_window_min) * 60000U;
    if (in.prov_boot && (in.uptime_ms < window_ms)) { return true; }
    const uint32_t fail_limit_ms = static_cast<uint32_t>(in.wifi_fail_min) * 60000U;
    if ((in.wifi_fail_ms > 0U) && (in.wifi_fail_ms >= fail_limit_ms)) { return true; }
    return false;
}
