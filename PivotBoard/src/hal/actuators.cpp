#include "hal/actuators.h"

#include <Arduino.h>
#include <math.h>

#include "build_config.h"

namespace {
float clamp1(float v) {
    if (isnan(v)) { return 0.0F; }
    if (v > 1.0F) { return 1.0F; }
    if (v < -1.0F) { return -1.0F; }
    return v;
}

constexpr uint8_t kRollCh = static_cast<uint8_t>(ACT_ROLL_CHANNEL - 1U);
static_assert((ACT_ROLL_CHANNEL == 1U) || (ACT_ROLL_CHANNEL == 2U), "ACT_ROLL_CHANNEL must be 1 or 2");
static_assert(((ACT_ROLL_DIR == 1) || (ACT_ROLL_DIR == -1)) && ((ACT_PITCH_DIR == 1) || (ACT_PITCH_DIR == -1)),
              "ACT_*_DIR must be +1 or -1");
uint8_t channelOf(Axis a) { return (a == Axis::kRoll) ? kRollCh : static_cast<uint8_t>(1U - kRollCh); }
int dirOf(Axis a) { return (a == Axis::kRoll) ? ACT_ROLL_DIR : ACT_PITCH_DIR; }
[[maybe_unused]] Axis axisOf(uint8_t ch) { return (ch == kRollCh) ? Axis::kRoll : Axis::kPitch; }
}

#if PIVOT_SIM
#include "sim/sim_world.h"

namespace {
// Simulated actuators (src/sim), mapped with the same constants as the real driver.
class SimActuators final : public IActuators {
public:
    bool begin() override { return true; }
    void write(Axis axis, float cmd) override {
        sim::setActuator(static_cast<uint8_t>(axis), cmd);
        cmd_[channelOf(axis)] = cmd * static_cast<float>(dirOf(axis));
    }
    int32_t encoderCounts(Axis axis) override { return sim::encoderCounts(static_cast<uint8_t>(axis)); }
    bool home() override { return sim::home(); }
    bool available() const override { return true; }
    void writeChannel(uint8_t ch, float cmd) override {
        if (ch > 1U) { return; }
        const Axis a = axisOf(ch);
        cmd_[ch] = clamp1(cmd);
        sim::setActuator(static_cast<uint8_t>(a), cmd_[ch] * static_cast<float>(dirOf(a)));
    }
    void status(ActuatorStatus* s) const override {
        for (uint8_t ch = 0U; ch < 2U; ++ch) {
            const Axis a = axisOf(ch);
            s->counts[ch] = dirOf(a) * sim::encoderCounts(static_cast<uint8_t>(a));
            s->volts[ch] = cmd_[ch] * ACT_VOLT_CAP;
        }
        s->homed = true;
        s->homing = false;
        s->fault = kActOk;
    }
private:
    float cmd_[2] = {0.0F, 0.0F};
};
}

IActuators& boardActuators() {
    static SimActuators act;
    return act;
}

#else
// ============================================================== H-bridge driver
// DFR0601 (default) or IBT-2, chosen by ACT_DRIVER; only the pin output stage differs.
#include <atomic>
#include <driver/gpio.h>
#include <driver/pulse_cnt.h>
#include <esp_timer.h>

#include "pins.h"
#include "util/log.h"

namespace {
constexpr const char* TAG = "act";
constexpr uint32_t kPwmMax = (1U << ACT_PWM_BITS) - 1U;
constexpr uint32_t kHomeRestartMs = 200U;
constexpr uint32_t kHomeMinDriveMs = 1000U;
constexpr uint32_t kWatchdogPeriodUs = 20000U;
constexpr float kMinCmd = 0.002F;            // below this |u| the output is off (no chatter around 0)

#if ACT_DRIVER == ACT_DRIVER_DFR0601
struct ChannelPins {
    int8_t pwm, a, b, enc_a, enc_b;
};
constexpr ChannelPins kPins[2] = {
    {pins::kAct1Pwm, pins::kAct1InA, pins::kAct1InB, pins::kAct1EncA, pins::kAct1EncB},
    {pins::kAct2Pwm, pins::kAct2InA, pins::kAct2InB, pins::kAct2EncA, pins::kAct2EncB},
};
constexpr const char* kDriverName = "DFR0601";
#else
struct ChannelPins {
    int8_t pwm, a, b, enc_a, enc_b;
};
constexpr ChannelPins kPins[2] = {
    {pins::kAct1En, pins::kAct1Rpwm, pins::kAct1Lpwm, pins::kAct1EncA, pins::kAct1EncB},
    {pins::kAct2En, pins::kAct2Rpwm, pins::kAct2Lpwm, pins::kAct2EncA, pins::kAct2EncB},
};
constexpr const char* kDriverName = "IBT-2";
#endif
constexpr bool canReverse(uint8_t ch) { return kPins[ch].b >= 0; }

class HBridgeActuators final : public IActuators {
public:
    bool begin() override {
        ok_ = true;
        for (uint8_t ch = 0U; ch < 2U; ++ch) { ok_ = initChannel(ch) && ok_; }
        if (ok_) {
            esp_timer_create_args_t args{};
            args.callback = [](void* self) { static_cast<HBridgeActuators*>(self)->watchdog(); };
            args.arg = this;
            args.name = "act_wd";
            esp_timer_handle_t t = nullptr;
            ok_ = (esp_timer_create(&args, &t) == ESP_OK) && (esp_timer_start_periodic(t, kWatchdogPeriodUs) == ESP_OK);
        }
        LOGI(TAG, "%s actuators %s: cap %.1f V of %.1f V, roll = actuator %u", kDriverName, ok_ ? "up" : "FAILED",
             ACT_VOLT_CAP, ACT_SUPPLY_V, static_cast<unsigned>(ACT_ROLL_CHANNEL));
        for (uint8_t ch = 0U; ch < 2U; ++ch) {
            if (!canReverse(ch)) { LOGW(TAG, "actuator %u has no reverse pin: \"-\" refused, no homing", ch + 1U); }
        }
        return ok_;
    }

    void write(Axis axis, float cmd) override {
        touch();
        if (homingActive()) { return; }
        drive(channelOf(axis), static_cast<float>(dirOf(axis)) * clamp1(cmd));
    }
    int32_t encoderCounts(Axis axis) override { return dirOf(axis) * counts(channelOf(axis)); }
    bool available() const override { return ok_; }

    void writeChannel(uint8_t ch, float cmd) override {
        touch();
        if ((ch > 1U) || homingActive()) { return; }
        drive(ch, clamp1(cmd));
    }

    void status(ActuatorStatus* s) const override {
        for (uint8_t ch = 0U; ch < 2U; ++ch) {
            s->counts[ch] = counts(ch);
            s->volts[ch] = volts_[ch];
        }
        s->homed = homed_;
        s->homing = homingActive();
        s->fault = fault_;
    }
    bool homing() const override { return homingActive(); }
    void stopHoming() override {
        if (!home_running_) { return; }
        home_running_ = false;
        setVolts(0, 0.0F);
        setVolts(1, 0.0F);
        LOGW(TAG, "homing aborted");
    }
    uint8_t fault() const override { return fault_; }
    void setStallCheck(bool on) override {
        stall_check_ = on;
        LOGW(TAG, "stall detection %s", on ? "ON" : "OFF (testing only)");
    }
    bool stallCheck() const override { return stall_check_; }
    void clearFault() override {
        fault_ = kActOk;
        const uint32_t now = millis();
        for (uint32_t& t : moved_ms_) { t = now; }
    }
    void zeroHere() override {
        for (uint8_t ch = 0U; ch < 2U; ++ch) { offset_[ch] = rawCounts(ch); }
        homed_ = true;
        limits_set_ = false;
        LOGI(TAG, "centre set by hand: counts zeroed");
    }
    void setLimits(const int32_t min[2], const int32_t max[2]) override {
        for (uint8_t ch = 0U; ch < 2U; ++ch) {
            lim_min_[ch] = min[ch];
            lim_max_[ch] = max[ch];
        }
        limits_set_ = true;
        LOGI(TAG, "encoder limits: actuator 1 %ld..%ld, actuator 2 %ld..%ld", static_cast<long>(min[0]),
             static_cast<long>(max[0]), static_cast<long>(min[1]), static_cast<long>(max[1]));
    }
    void clearLimits() override { limits_set_ = false; }

    // End-stop homing (not used by the control core): to the "-" end stop, then half a stroke = 0.
    bool home() override {
        const uint32_t now = millis();
        touch();
        if (!home_running_ || ((now - last_home_call_ms_) > kHomeRestartMs)) {
            home_running_ = true;
            homed_ = false;
            limits_set_ = false;
            home_start_ms_ = now;
            for (uint8_t ch = 0U; ch < 2U; ++ch) {
                phase_[ch] = Phase::kToStop;
                phase_ms_[ch] = now;
                last_raw_[ch] = rawCounts(ch);
                start_raw_[ch] = last_raw_[ch];
                moved_ms_[ch] = now;
            }
            LOGI(TAG, "homing: to the end stops");
        }
        last_home_call_ms_ = now;
        if (!canReverse(0U) || !canReverse(1U)) {
            fault_ = kActNoReverse;
            home_running_ = false;
            return false;
        }
        if (fault_ != kActOk) {
            setVolts(0, 0.0F);
            setVolts(1, 0.0F);
            return false;
        }
        if ((now - home_start_ms_) > ACT_HOME_TIMEOUT_MS) {
            LOGE(TAG, "homing timed out");
            fault_ = kActHomeTimeout;
            setVolts(0, 0.0F);
            setVolts(1, 0.0F);
            home_running_ = false;
            return false;
        }
        bool all = true;
        for (uint8_t ch = 0U; ch < 2U; ++ch) {
            const int32_t raw = rawCounts(ch);
            if (raw != last_raw_[ch]) {
                last_raw_[ch] = raw;
                moved_ms_[ch] = now;
            }
            switch (phase_[ch]) {
                case Phase::kToStop:
                    if ((raw - start_raw_[ch]) > kHomeWrongWayCounts) {
                        homeEncoderFault(ch, "counts UP while driving \"-\": flip ACT_ENC_SIGN or the motor wires");
                        return false;
                    }
                    setVolts(ch, -ACT_HOME_V);
                    if (((now - phase_ms_[ch]) >= kHomeMinDriveMs) && ((now - moved_ms_[ch]) >= ACT_HOME_STILL_MS)) {
                        end_[ch] = raw;
                        phase_[ch] = Phase::kToCentre;
                        phase_ms_[ch] = now;
                        setVolts(ch, 0.0F);
                    }
                    break;
                case Phase::kToCentre:
                    if ((raw - end_[ch]) >= (ACT_STROKE_COUNTS / 2)) {
                        setVolts(ch, 0.0F);
                        offset_[ch] = raw;
                        phase_[ch] = Phase::kDone;
                        LOGI(TAG, "actuator %u homed (end stop at %ld)", ch + 1U, static_cast<long>(end_[ch]));
                    } else if ((raw - end_[ch]) < -kHomeWrongWayCounts) {
                        homeEncoderFault(ch, "counts DOWN while driving \"+\": flip ACT_ENC_SIGN or the motor wires");
                        return false;
                    } else if (((now - phase_ms_[ch]) > (ACT_REVERSE_DEAD_MS + ACT_HOME_STILL_MS)) &&
                               ((now - moved_ms_[ch]) >= ACT_HOME_STILL_MS)) {
                        // Without this, a dead encoder looks like "at the end stop" in kToStop and
                        // then drives "+" at full voltage into the other end stop until the timeout.
                        homeEncoderFault(ch, "no encoder counts while driving \"+\" (encoder power / pull-ups / wiring)");
                        return false;
                    } else if ((now - phase_ms_[ch]) >= ACT_REVERSE_DEAD_MS) {
                        setVolts(ch, ACT_HOME_V);
                    }
                    break;
                case Phase::kDone:
                    setVolts(ch, 0.0F);
                    break;
            }
            all = all && (phase_[ch] == Phase::kDone);
        }
        if (all) {
            homed_ = true;
            home_running_ = false;
        }
        return all;
    }

    // esp_timer task: the control task stopped commanding -> coast both.
    void watchdog() {
        if ((millis() - last_touch_ms_.load()) > ACT_WATCHDOG_MS) {
            if ((volts_[0] != 0.0F) || (volts_[1] != 0.0F)) { LOGW(TAG, "watchdog: no command, coasting"); }
            setVolts(0, 0.0F);
            setVolts(1, 0.0F);
        }
    }

private:
    enum class Phase : uint8_t { kToStop, kToCentre, kDone };
    static constexpr int32_t kHomeWrongWayCounts = 50;

    void homeEncoderFault(uint8_t ch, const char* why) {
        LOGE(TAG, "homing actuator %u: %s", ch + 1U, why);
        fault_ = (ch == 0U) ? kActHomeEnc1 : kActHomeEnc2;
        setVolts(0, 0.0F);
        setVolts(1, 0.0F);
        home_running_ = false;
    }

    bool initChannel(uint8_t ch) {
        const ChannelPins& p = kPins[ch];
        bool ok = initOutputs(p);

        if (p.enc_a < 34) { gpio_pullup_en(static_cast<gpio_num_t>(p.enc_a)); }
        if (p.enc_b < 34) { gpio_pullup_en(static_cast<gpio_num_t>(p.enc_b)); }

        pcnt_unit_config_t ucfg{};
        ucfg.low_limit = -32768;
        ucfg.high_limit = 32767;
        ucfg.flags.accum_count = 1;
        ok = ok && (pcnt_new_unit(&ucfg, &unit_[ch]) == ESP_OK);
        pcnt_glitch_filter_config_t fcfg{};
        fcfg.max_glitch_ns = ACT_ENC_GLITCH_NS;
        ok = ok && (pcnt_unit_set_glitch_filter(unit_[ch], &fcfg) == ESP_OK);
        pcnt_chan_config_t ca{};
        ca.edge_gpio_num = p.enc_a;
        ca.level_gpio_num = p.enc_b;
        pcnt_chan_config_t cb{};
        cb.edge_gpio_num = p.enc_b;
        cb.level_gpio_num = p.enc_a;
        pcnt_channel_handle_t chan_a = nullptr;
        pcnt_channel_handle_t chan_b = nullptr;
        ok = ok && (pcnt_new_channel(unit_[ch], &ca, &chan_a) == ESP_OK) &&
             (pcnt_new_channel(unit_[ch], &cb, &chan_b) == ESP_OK);
        ok = ok &&
             (pcnt_channel_set_edge_action(chan_a, PCNT_CHANNEL_EDGE_ACTION_DECREASE, PCNT_CHANNEL_EDGE_ACTION_INCREASE) == ESP_OK) &&
             (pcnt_channel_set_level_action(chan_a, PCNT_CHANNEL_LEVEL_ACTION_KEEP, PCNT_CHANNEL_LEVEL_ACTION_INVERSE) == ESP_OK) &&
             (pcnt_channel_set_edge_action(chan_b, PCNT_CHANNEL_EDGE_ACTION_INCREASE, PCNT_CHANNEL_EDGE_ACTION_DECREASE) == ESP_OK) &&
             (pcnt_channel_set_level_action(chan_b, PCNT_CHANNEL_LEVEL_ACTION_KEEP, PCNT_CHANNEL_LEVEL_ACTION_INVERSE) == ESP_OK);
        ok = ok && (pcnt_unit_add_watch_point(unit_[ch], 32767) == ESP_OK) &&
             (pcnt_unit_add_watch_point(unit_[ch], -32768) == ESP_OK);
        ok = ok && (pcnt_unit_enable(unit_[ch]) == ESP_OK) && (pcnt_unit_clear_count(unit_[ch]) == ESP_OK) &&
             (pcnt_unit_start(unit_[ch]) == ESP_OK);
        if (!ok) { LOGE(TAG, "actuator %u init failed", ch + 1U); }
        moved_ms_[ch] = millis();
        return ok;
    }

    int32_t rawCounts(uint8_t ch) const {
        int c = 0;
        if (unit_[ch] != nullptr) { (void)pcnt_unit_get_count(unit_[ch], &c); }
        return ACT_ENC_SIGN[ch] * static_cast<int32_t>(c);
    }
    int32_t counts(uint8_t ch) const { return rawCounts(ch) - offset_[ch]; }

    bool homingActive() const { return home_running_ && ((millis() - last_home_call_ms_) <= kHomeRestartMs); }
    void touch() { last_touch_ms_.store(millis()); }

    // Normalised command -> volts, with deadband, limits, reversal dead time and stall detection.
    void drive(uint8_t ch, float cmd) {
        const uint32_t now = millis();
        float v = 0.0F;
        if (fabsf(cmd) >= kMinCmd) {
            v = copysignf(ACT_DEADBAND_V + (fabsf(cmd) * (ACT_VOLT_CAP - ACT_DEADBAND_V)), cmd);
        }
        if (fault_ != kActOk) { v = 0.0F; }
        if (homed_) {
            const int32_t c = counts(ch);
            const int32_t hi = limits_set_ ? lim_max_[ch] : ACT_SOFT_LIMIT_COUNTS;
            const int32_t lo = limits_set_ ? lim_min_[ch] : -ACT_SOFT_LIMIT_COUNTS;
            if (((v > 0.0F) && (c >= hi)) || ((v < 0.0F) && (c <= lo))) { v = 0.0F; }
        }
        int8_t sgn = (v > 0.0F) ? 1 : ((v < 0.0F) ? -1 : 0);
        if ((sgn != 0) && (sgn == -last_moving_dir_[ch]) &&
            ((dir_[ch] != 0) || ((now - stop_ms_[ch]) < ACT_REVERSE_DEAD_MS))) {
            v = 0.0F;
            sgn = 0;
        }
        if ((sgn < 0) && !canReverse(ch)) {
            v = 0.0F;
            sgn = 0;
        }
        if ((sgn == 0) && (dir_[ch] != 0)) { stop_ms_[ch] = now; }
        dir_[ch] = sgn;
        if (sgn != 0) { last_moving_dir_[ch] = sgn; }
        const int32_t raw = rawCounts(ch);
        if (!stall_check_ || (raw != last_raw_[ch]) || (fabsf(v) < ACT_STALL_V)) {
            last_raw_[ch] = raw;
            moved_ms_[ch] = now;
        } else if ((now - moved_ms_[ch]) > ACT_STALL_MS) {
            fault_ = (ch == 0U) ? kActStall1 : kActStall2;
            LOGE(TAG, "actuator %u stalled at %.1f V", ch + 1U, v);
            v = 0.0F;
        }
        setVolts(ch, v);
    }

    static uint32_t dutyOf(float v) {
        float d = fabsf(v) / ACT_SUPPLY_V;
        if (d > 1.0F) { d = 1.0F; }
        return static_cast<uint32_t>(lroundf(d * static_cast<float>(kPwmMax)));
    }

#if ACT_DRIVER == ACT_DRIVER_DFR0601
    static bool initOutputs(const ChannelPins& p) {
        pinMode(p.a, OUTPUT);
        digitalWrite(p.a, LOW);
        if (p.b >= 0) {
            pinMode(p.b, OUTPUT);
            digitalWrite(p.b, LOW);
        }
        const bool ok = ledcAttach(p.pwm, ACT_PWM_HZ, ACT_PWM_BITS);
        ledcWrite(p.pwm, 0U);
        return ok;
    }

    void setVolts(uint8_t ch, float v_cmd) {
        const ChannelPins& p = kPins[ch];
        const float v = static_cast<float>(ACT_MOTOR_SIGN[ch]) * v_cmd;
        const uint32_t duty = dutyOf(v);
        if ((v == 0.0F) || (duty == 0U) || ((v < 0.0F) && (p.b < 0))) {
            ledcWrite(p.pwm, 0U);
            digitalWrite(p.a, LOW);
            if (p.b >= 0) { digitalWrite(p.b, LOW); }
            volts_[ch] = 0.0F;
            return;
        }
        if (v > 0.0F) {
            if (p.b >= 0) { digitalWrite(p.b, LOW); }
            digitalWrite(p.a, HIGH);
        } else {
            digitalWrite(p.a, LOW);
            digitalWrite(p.b, HIGH);
        }
        ledcWrite(p.pwm, duty);
        volts_[ch] = v_cmd;
    }
#else
    static bool initOutputs(const ChannelPins& p) {
        pinMode(p.pwm, OUTPUT);
        digitalWrite(p.pwm, LOW);
        const bool ok = ledcAttach(p.a, ACT_PWM_HZ, ACT_PWM_BITS) && ledcAttach(p.b, ACT_PWM_HZ, ACT_PWM_BITS);
        ledcWrite(p.a, 0U);
        ledcWrite(p.b, 0U);
        return ok;
    }

    void setVolts(uint8_t ch, float v_cmd) {
        const ChannelPins& p = kPins[ch];
        const float v = static_cast<float>(ACT_MOTOR_SIGN[ch]) * v_cmd;
        const uint32_t duty = dutyOf(v);
        if ((v == 0.0F) || (duty == 0U)) {
            digitalWrite(p.pwm, LOW);
            ledcWrite(p.a, 0U);
            ledcWrite(p.b, 0U);
            volts_[ch] = 0.0F;
            return;
        }
        if (v > 0.0F) {
            ledcWrite(p.b, 0U);
            ledcWrite(p.a, duty);
        } else {
            ledcWrite(p.a, 0U);
            ledcWrite(p.b, duty);
        }
        digitalWrite(p.pwm, HIGH);
        volts_[ch] = v_cmd;
    }
#endif

    bool ok_ = false;
    pcnt_unit_handle_t unit_[2] = {nullptr, nullptr};
    int32_t offset_[2] = {0, 0};
    float volts_[2] = {0.0F, 0.0F};
    int8_t dir_[2] = {0, 0};
    int8_t last_moving_dir_[2] = {0, 0};
    uint32_t stop_ms_[2] = {0U, 0U};
    int32_t last_raw_[2] = {0, 0};
    uint32_t moved_ms_[2] = {0U, 0U};
    uint8_t fault_ = kActOk;
    bool stall_check_ = true;
    bool limits_set_ = false;
    int32_t lim_min_[2] = {0, 0};
    int32_t lim_max_[2] = {0, 0};
    std::atomic<uint32_t> last_touch_ms_{0U};
    bool homed_ = false;
    bool home_running_ = false;
    uint32_t home_start_ms_ = 0U;
    uint32_t last_home_call_ms_ = 0U;
    Phase phase_[2] = {Phase::kDone, Phase::kDone};
    uint32_t phase_ms_[2] = {0U, 0U};
    int32_t end_[2] = {0, 0};
    int32_t start_raw_[2] = {0, 0};
};
}

IActuators& boardActuators() {
    static HBridgeActuators act;
    return act;
}
#endif

void ActuatorOutput::apply(bool enabled, float u_roll, float u_pitch, float dt_s) {
    const float target[2] = {enabled ? clamp1(u_roll) : 0.0F, enabled ? clamp1(u_pitch) : 0.0F};
    const float max_step = ACTUATOR_MAX_SLEW_PER_S * dt_s;
    for (int i = 0; i < 2; ++i) {
        if (!enabled) {
            cur_[i] = 0.0F;
        } else {
            const float d = target[i] - cur_[i];
            cur_[i] += (fabsf(d) <= max_step) ? d : ((d > 0.0F) ? max_step : -max_step);
        }
    }
    hw_.write(Axis::kRoll, cur_[0]);
    hw_.write(Axis::kPitch, cur_[1]);
}

void ActuatorOutput::stopNow() {
    cur_[0] = 0.0F;
    cur_[1] = 0.0F;
    hw_.write(Axis::kRoll, 0.0F);
    hw_.write(Axis::kPitch, 0.0F);
}

bool ActuatorOutput::moving() const { return (cur_[0] != 0.0F) || (cur_[1] != 0.0F); }
