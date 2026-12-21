#pragma once

#include <stdint.h>

#include "build_config.h"

enum class OpState : uint8_t {
    kBoot = 0,
    kSelfTest,
    kIdle,
    kCalibrating,
    kReady,
    kPassive,
    kActive,
    kPaused,
    kFault,
    kMaintenance,
    kOtaUpdating,
};

enum class ConnState : uint8_t {
    kUnprovisioned = 0,
    kProvisioning,
    kWifiConnecting,
    kRegistering,
    kOnline,
    kOffline,
};

enum class FaultCode : uint16_t {
    kNone = 0,
    kEstop = 1,
    kLoadCellTimeout = 2,
    kSensorNaN = 3,
    kCellSaturated = 4,
    kTiltLimit = 5,
    kLoadSanity = 6,
    kLoopOverrun = 7,
    kSelfTestFailed = 8,
    kImuTimeout = 9,
    kActuatorFault = 10,
};

struct Command {
    uint32_t cmd_id;
    uint8_t cmd;
};

struct EventRecord {
    uint8_t len;
    uint8_t data[EVENT_MAX_PAYLOAD];
};

const char* opStateName(OpState s);
const char* connStateName(ConnState s);
const char* faultName(FaultCode f);
