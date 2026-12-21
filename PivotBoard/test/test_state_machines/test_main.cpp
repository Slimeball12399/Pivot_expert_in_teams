// Connectivity SM, BLE policy, command handler, safety monitor.
#include <string.h>
#include <unity.h>

#include "app/command_handler.h"
#include "app/conn_state_machine.h"
#include "control/safety_monitor.h"
#include "protocol/wire_format.h"
#include "telemetry/packet_codec.h"

void setUp() {}
void tearDown() {}

void test_conn_sm() {
    ConnStateMachine c;
    c.update(ConnInputs{false, false, false, false});
    TEST_ASSERT_TRUE(c.state() == ConnState::kUnprovisioned);
    c.update(ConnInputs{false, true, false, false});
    TEST_ASSERT_TRUE(c.state() == ConnState::kProvisioning);
    c.update(ConnInputs{true, false, false, false});
    TEST_ASSERT_TRUE(c.state() == ConnState::kWifiConnecting);
    c.update(ConnInputs{true, false, true, false});
    TEST_ASSERT_TRUE(c.state() == ConnState::kRegistering);
    c.update(ConnInputs{true, false, true, true});
    TEST_ASSERT_TRUE(c.state() == ConnState::kOnline);
    c.update(ConnInputs{true, false, false, false});
    TEST_ASSERT_TRUE(c.state() == ConnState::kOffline);
    c.update(ConnInputs{true, false, true, true});
    TEST_ASSERT_TRUE(c.state() == ConnState::kOnline);
}

void test_ble_policy() {
    BlePolicyInputs in{true, 0, 60000U, OpState::kIdle, 5, 3, false};
    TEST_ASSERT_FALSE(blePolicyWantsOn(in));
    in.prov_boot = true;
    TEST_ASSERT_TRUE(blePolicyWantsOn(in));
    in.op_state = OpState::kFault;
    TEST_ASSERT_TRUE(blePolicyWantsOn(in));
    in.op_state = OpState::kIdle;
    in.uptime_ms = 10U * 60000U;
    TEST_ASSERT_FALSE(blePolicyWantsOn(in));
    in.prov_boot = false;
    in.wifi_fail_ms = 3U * 60000U;
    TEST_ASSERT_TRUE(blePolicyWantsOn(in));
    in.has_credentials = false;
    in.wifi_fail_ms = 0;
    TEST_ASSERT_TRUE(blePolicyWantsOn(in));
    const OpState never[] = {OpState::kCalibrating, OpState::kReady, OpState::kPassive, OpState::kActive,
                             OpState::kPaused, OpState::kOtaUpdating};
    for (OpState s : never) {
        in.op_state = s;
        TEST_ASSERT_FALSE(blePolicyWantsOn(in));
    }
}

void test_command_dedupe() {
    CommandHandler h;
    uint8_t f[5];
    codec::putU32(f, 77);
    f[4] = wire::kCmdCalibrate;
    Command c{};
    bool ok = false;
    uint8_t reason = 0;
    TEST_ASSERT_TRUE(h.onFrame(f, 5, &c, &ok, &reason) == CmdParse::kNew);
    TEST_ASSERT_EQUAL_UINT32(77, c.cmd_id);
    TEST_ASSERT_EQUAL_UINT8(wire::kCmdCalibrate, c.cmd);
    TEST_ASSERT_TRUE(h.onFrame(f, 5, &c, &ok, &reason) == CmdParse::kDuplicatePending);
    h.recordResult(77, false, wire::kReasonBusy);
    TEST_ASSERT_TRUE(h.onFrame(f, 5, &c, &ok, &reason) == CmdParse::kDuplicateDone);
    TEST_ASSERT_FALSE(ok);
    TEST_ASSERT_EQUAL_UINT8(wire::kReasonBusy, reason);
    TEST_ASSERT_TRUE(h.onFrame(f, 4, &c, &ok, &reason) == CmdParse::kMalformed);
}

void test_command_dedupe_keeps_last_64() {
    CommandHandler h;
    uint8_t f[5];
    f[4] = wire::kCmdClearFault;
    Command c{};
    bool ok = false;
    uint8_t reason = 0;
    for (uint32_t id = 1; id <= 65; ++id) {
        codec::putU32(f, id);
        TEST_ASSERT_TRUE(h.onFrame(f, 5, &c, &ok, &reason) == CmdParse::kNew);
    }
    codec::putU32(f, 1);
    TEST_ASSERT_TRUE(h.onFrame(f, 5, &c, &ok, &reason) == CmdParse::kNew);
    codec::putU32(f, 65);
    TEST_ASSERT_TRUE(h.onFrame(f, 5, &c, &ok, &reason) == CmdParse::kDuplicatePending);
}

void test_safety_priorities() {
    SafetyMonitor m(SafetyLimits{6.0F, 250.0F, -10.0F, 3});
    SafetyInputs in{};
    in.loads_fresh = true;
    in.imu_fresh = true;
    in.check_loads = true;
    in.check_load_range = true;
    for (int i = 0; i < 4; ++i) { in.loads_kg[i] = 10.0F; }
    TEST_ASSERT_TRUE(m.check(in) == FaultCode::kNone);
    for (int i = 0; i < 4; ++i) { in.loads_kg[i] = -20.0F; }
    TEST_ASSERT_TRUE(m.check(in) == FaultCode::kLoadSanity);
    in.check_load_range = false;
    TEST_ASSERT_TRUE(m.check(in) == FaultCode::kNone);
    in.check_load_range = true;
    for (int i = 0; i < 4; ++i) { in.loads_kg[i] = 10.0F; }
    in.roll_deg = 7.0F;
    TEST_ASSERT_TRUE(m.check(in) == FaultCode::kTiltLimit);
    in.estop = true;
    TEST_ASSERT_TRUE(m.check(in) == FaultCode::kEstop);
    in.estop = false;
    in.roll_deg = 0.0F;
    in.loads_fresh = false;
    TEST_ASSERT_TRUE(m.check(in) == FaultCode::kLoadCellTimeout);
    in.loads_fresh = true;
    in.loop_overrun = true;
    TEST_ASSERT_TRUE(m.check(in) == FaultCode::kNone);
    TEST_ASSERT_TRUE(m.check(in) == FaultCode::kNone);
    TEST_ASSERT_TRUE(m.check(in) == FaultCode::kLoopOverrun);
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_conn_sm);
    RUN_TEST(test_ble_policy);
    RUN_TEST(test_command_dedupe);
    RUN_TEST(test_command_dedupe_keeps_last_64);
    RUN_TEST(test_safety_priorities);
    return UNITY_END();
}
