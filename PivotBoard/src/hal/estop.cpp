#include "hal/estop.h"

#include <Arduino.h>
#include <atomic>

#include "build_config.h"
#include "pins.h"
#include "util/log.h"
#if PIVOT_SIM
#include "sim/sim_world.h"
#endif

namespace estop {
namespace {
std::atomic<bool> g_latched{false};

bool levelActive() {
#if PIVOT_SIM
    return sim::estopHeld();
#endif
    if (pins::kEstop < 0) { return false; }
    const int v = digitalRead(pins::kEstop);
    return pins::kEstopActiveHigh ? (v == HIGH) : (v == LOW);
}

void IRAM_ATTR onEdge() {
    if (levelActive()) { g_latched.store(true); }
}
}

void begin() {
#if PIVOT_SIM
    LOGW("estop", "E-stop SIMULATED (web page button)");
    return;
#endif
    if (pins::kEstop < 0) {
        LOGW("estop", "E-stop pin not configured (pins.h TODO): E-stop input is INACTIVE");
        return;
    }
    pinMode(pins::kEstop, INPUT_PULLUP);  // NC switch to GND: open (pressed or cut) reads HIGH
    attachInterrupt(digitalPinToInterrupt(pins::kEstop), onEdge, CHANGE);
    if (levelActive()) { g_latched.store(true); }
}

bool active() {
    const bool level = levelActive();
#if PIVOT_SIM
    if (level) { g_latched.store(true); }
#endif
    return g_latched.load() || level;
}

void clearLatch() { g_latched.store(levelActive()); }

bool configured() { return PIVOT_SIM || (pins::kEstop >= 0); }
}
