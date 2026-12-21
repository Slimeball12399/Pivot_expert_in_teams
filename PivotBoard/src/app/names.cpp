#include "app/events.h"

const char* opStateName(OpState s) {
    switch (s) {
        case OpState::kBoot: return "BOOT";
        case OpState::kSelfTest: return "SELF_TEST";
        case OpState::kIdle: return "IDLE";
        case OpState::kCalibrating: return "CALIBRATING";
        case OpState::kReady: return "READY";
        case OpState::kPassive: return "PASSIVE";
        case OpState::kActive: return "ACTIVE";
        case OpState::kPaused: return "PAUSED";
        case OpState::kFault: return "FAULT";
        case OpState::kMaintenance: return "MAINTENANCE";
        case OpState::kOtaUpdating: return "OTA_UPDATING";
        default: return "?";
    }
}

const char* faultName(FaultCode f) {
    switch (f) {
        case FaultCode::kNone: return "none";
        case FaultCode::kEstop: return "E-stop";
        case FaultCode::kLoadCellTimeout: return "load cell timeout";
        case FaultCode::kSensorNaN: return "sensor NaN";
        case FaultCode::kCellSaturated: return "load cell saturated";
        case FaultCode::kTiltLimit: return "tilt limit";
        case FaultCode::kLoadSanity: return "total load out of range";
        case FaultCode::kLoopOverrun: return "control loop overrun";
        case FaultCode::kSelfTestFailed: return "self-test failed";
        case FaultCode::kImuTimeout: return "IMU timeout";
        case FaultCode::kActuatorFault: return "actuator fault";
        default: return "?";
    }
}
