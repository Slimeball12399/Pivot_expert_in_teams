#include "hal/imu.h"

#include <math.h>

#include "build_config.h"
#if PIVOT_SIM
#include "sim/sim_world.h"
#else
#if IMU_TYPE == IMU_TYPE_ICM20948
#include <Adafruit_ICM20948.h>
#elif IMU_TYPE == IMU_TYPE_BNO08X
#include <Adafruit_BNO08x.h>
#endif
#include <Wire.h>

#include "util/log.h"
#endif

namespace {
constexpr float kGravity = 9.81F;
constexpr float kMagNorth = 17.0F;
constexpr float kMagDown = 46.0F;
}

bool StubImu::read(ImuReading* out) {
    out->accel[0] = 0.0F; out->accel[1] = 0.0F; out->accel[2] = kGravity;
    out->gyro[0] = 0.0F;  out->gyro[1] = 0.0F;  out->gyro[2] = 0.0F;
    out->mag[0] = kMagNorth; out->mag[1] = 0.0F; out->mag[2] = kMagDown;
    return true;
}

#if PIVOT_SIM
namespace {
class SimImu final : public IImu {
public:
    bool begin() override { return true; }
    bool read(ImuReading* out) override { sim::readImu(out); return true; }
    const char* name() const override { return "simulated"; }
};
}

IImu& boardImu() {
    static SimImu imu;
    return imu;
}

#else
namespace {
constexpr const char* TAG = "imu";

void selectMux() {
    if (IMU_MUX_CHANNEL < 0) { return; }
    Wire.beginTransmission(TCA9548A_ADDR);
    constexpr int kCh = (IMU_MUX_CHANNEL >= 0) ? IMU_MUX_CHANNEL : 0;
    Wire.write(static_cast<uint8_t>(1U << kCh));
    (void)Wire.endTransmission();
}

void toBody(const float chip[3], float body[3]) {
    for (int i = 0; i < 3; ++i) {
        const int8_t k = IMU_BODY_FROM_CHIP[i];
        const int idx = ((k < 0) ? -k : k) - 1;
        body[i] = (k < 0) ? -chip[idx] : chip[idx];
    }
}

constexpr bool mountValid() {
    int seen = 0;
    for (int i = 0; i < 3; ++i) {
        const int a = (IMU_BODY_FROM_CHIP[i] < 0) ? -IMU_BODY_FROM_CHIP[i] : IMU_BODY_FROM_CHIP[i];
        if ((a < 1) || (a > 3)) { return false; }
        seen |= 1 << (a - 1);
    }
    return seen == 7;
}
static_assert(mountValid(), "IMU_BODY_FROM_CHIP must use each chip axis 1..3 exactly once");

void syntheticMag(const float g[3], float out[3]) {
    const float phi = atan2f(g[1], g[2]);
    const float theta = atan2f(-g[0], sqrtf((g[1] * g[1]) + (g[2] * g[2])));
    const float cp = cosf(phi), sp = sinf(phi), ct = cosf(theta), st = sinf(theta);
    const float x1 = ct * kMagNorth - st * kMagDown;
    const float z1 = st * kMagNorth + ct * kMagDown;
    out[0] = x1;
    out[1] = sp * z1;
    out[2] = cp * z1;
}

#if IMU_TYPE == IMU_TYPE_ICM20948
class Icm20948Imu final : public IImu {
public:
    bool begin() override {
        selectMux();
        if (!icm_.begin_I2C(IMU_I2C_ADDR, &Wire)) {
            LOGE(TAG, "ICM-20948 not found at 0x%02X (mux ch %d)", IMU_I2C_ADDR, IMU_MUX_CHANNEL);
            Wire.setClock(I2C_FREQ_HZ);
            return false;
        }
        icm_.setAccelRange(ICM20948_ACCEL_RANGE_4_G);
        icm_.setGyroRange(ICM20948_GYRO_RANGE_500_DPS);
        icm_.setGyroRateDivisor(IMU_GYRO_RATE_DIV);
        icm_.setAccelRateDivisor(IMU_ACCEL_RATE_DIV);
        (void)icm_.enableAccelDLPF(true, ICM20X_ACCEL_FREQ_50_4_HZ);
        (void)icm_.enableGyrolDLPF(true, ICM20X_GYRO_FREQ_51_2_HZ);
        (void)icm_.setMagDataRate(AK09916_MAG_DATARATE_100_HZ);
        Wire.setClock(I2C_FREQ_HZ);
        LOGI(TAG, "ICM-20948 up at 0x%02X, mount {%d,%d,%d}, magnetometer %s", IMU_I2C_ADDR,
             IMU_BODY_FROM_CHIP[0], IMU_BODY_FROM_CHIP[1], IMU_BODY_FROM_CHIP[2],
             IMU_USE_MAG ? "USED (calibrated)" : "not used (synthetic field)");
        ok_ = true;
        return true;
    }

    bool read(ImuReading* out) override {
        if (!ok_) { return false; }
        selectMux();
        sensors_event_t a, g, t, m;
        if (!icm_.getEvent(&a, &g, &t, &m)) { return false; }
        const float acc_chip[3] = {a.acceleration.x, a.acceleration.y, a.acceleration.z};
        const float gyr_chip[3] = {g.gyro.x, g.gyro.y, g.gyro.z};
        const float g2 = (acc_chip[0] * acc_chip[0]) + (acc_chip[1] * acc_chip[1]) + (acc_chip[2] * acc_chip[2]);
        if (g2 < 4.0F) { return false; }
        raw_mag_[0] = m.magnetic.x;
        raw_mag_[1] = -m.magnetic.y;
        raw_mag_[2] = -m.magnetic.z;
        have_mag_ = true;

        float f_body[3];
        toBody(acc_chip, f_body);
        for (int i = 0; i < 3; ++i) { out->accel[i] = -f_body[i]; }
        toBody(gyr_chip, out->gyro);
#if IMU_USE_MAG
        float d[3], cal[3];
        for (int i = 0; i < 3; ++i) { d[i] = raw_mag_[i] - MAG_HARD_IRON[i]; }
        for (int i = 0; i < 3; ++i) {
            cal[i] = (MAG_SOFT_IRON[i][0] * d[0]) + (MAG_SOFT_IRON[i][1] * d[1]) + (MAG_SOFT_IRON[i][2] * d[2]);
        }
        toBody(cal, out->mag);
#else
        syntheticMag(out->accel, out->mag);
#endif
        for (int i = 0; i < 3; ++i) {
            if (isnan(out->accel[i]) || isnan(out->gyro[i]) || isnan(out->mag[i])) { return false; }
        }
        return true;
    }

    const char* name() const override { return "ICM-20948"; }

    bool rawMag(float out[3]) const override {
        if (!have_mag_) { return false; }
        for (int i = 0; i < 3; ++i) { out[i] = raw_mag_[i]; }
        return true;
    }

private:
    Adafruit_ICM20948 icm_;
    bool ok_ = false;
    bool have_mag_ = false;
    float raw_mag_[3] = {0.0F, 0.0F, 0.0F};
};
#elif IMU_TYPE == IMU_TYPE_BNO08X
// sh2_close() calls shtp_close(NULL) after a failed sh2_open() and crashes on IMU re-init.
// Linked with -Wl,--wrap=shtp_close (platformio.ini): skip the close without an SHTP instance.
extern "C" void __real_shtp_close(void* instance);
extern "C" void __wrap_shtp_close(void* instance) {
    if (instance != nullptr) { __real_shtp_close(instance); }
}

// ============================================================== BNO08x
// SH-2 hub (Adafruit BNO08x): accelerometer, calibrated gyro, uncalibrated mag, chip frame.
// getSensorEvent() keeps only the last report of a packet and the hub packs accel + gyro
// together, so this driver uses its own sh2 callback and decodes every report.
class Bno08xImu final : public IImu {
public:
    bool begin() override {
        ok_ = false;
        selectMux();
        // Close a previous attempt that reached sh2_open: SHTP has one instance, a leaked one fails every retry.
        if (sh2_open_) {
            sh2_close();
            sh2_open_ = false;
        }
        Wire.beginTransmission(IMU_I2C_ADDR);
        if (Wire.endTransmission() != 0) {
            LOGE(TAG, "BNO08x not found at 0x%02X (mux ch %d)", IMU_I2C_ADDR, IMU_MUX_CHANNEL);
            return false;
        }
        sh2_open_ = true;
        const bool up = bno_.begin_I2C(IMU_I2C_ADDR, &Wire);
        Wire.setClock(I2C_FREQ_HZ);
        if (!up) {
            LOGE(TAG, "BNO08x at 0x%02X (mux ch %d) did not start (SH-2 open / product id failed)", IMU_I2C_ADDR,
                 IMU_MUX_CHANNEL);
            return false;
        }
        (void)sh2_setSensorCallback(&Bno08xImu::onSensor, this);
        (void)bno_.wasReset();
        if (!enableReports()) {
            LOGE(TAG, "BNO08x: enabling the reports failed");
            return false;
        }
        have_acc_ = have_gyr_ = have_mag_ = false;
        last_ms_ = millis();
        const sh2_ProductId_t& p = bno_.prodIds.entry[0];
        LOGI(TAG, "BNO08x up at 0x%02X (mux ch %d), part %lu sw %u.%u.%u, mount {%d,%d,%d}, %u Hz, magnetometer %s",
             IMU_I2C_ADDR, IMU_MUX_CHANNEL, static_cast<unsigned long>(p.swPartNumber), p.swVersionMajor,
             p.swVersionMinor, p.swVersionPatch, IMU_BODY_FROM_CHIP[0], IMU_BODY_FROM_CHIP[1], IMU_BODY_FROM_CHIP[2],
             static_cast<unsigned>(1000000U / IMU_BNO_REPORT_US), IMU_USE_MAG ? "USED (calibrated)" : "not used (synthetic field)");
        ok_ = true;
        return true;
    }

    bool read(ImuReading* out) override {
        if (!ok_) { return false; }
        selectMux();
        if (bno_.wasReset()) {
            ++resets_;
            LOGW(TAG, "BNO08x reset itself (%lu so far): re-enabling reports", static_cast<unsigned long>(resets_));
            (void)enableReports();
        }
        // One SHTP packet per sh2_service() (~2 ms). Stop once a new accel AND gyro are in (an empty
        // read costs as much as a real one); when called late, drain everything.
        const uint32_t call_ms = millis();
        const bool catch_up = (call_ms - last_call_ms_) > kCatchUpMs;
        last_call_ms_ = call_ms;
        new_acc_ = new_gyr_ = false;
        for (int i = 0; i < kMaxPacketsPerRead; ++i) {
            const uint32_t before = events_;
            ++reads_;
            sh2_service();
            if (events_ == before) { break; }
            if (new_acc_ && new_gyr_ && !catch_up) { break; }
        }
        const uint32_t now = millis();
        if (fresh_) {
            fresh_ = false;
            last_ms_ = now;
        }
        if (!have_acc_ || !have_gyr_ || ((now - last_ms_) > kStaleMs)) { return false; }
        const float g2 = (acc_[0] * acc_[0]) + (acc_[1] * acc_[1]) + (acc_[2] * acc_[2]);
        if (g2 < 4.0F) { return false; }

        float f_body[3];
        toBody(acc_, f_body);
        for (int i = 0; i < 3; ++i) { out->accel[i] = -f_body[i]; }
        toBody(gyr_, out->gyro);
#if IMU_USE_MAG
        if (!have_mag_) { return false; }
        float d[3], cal[3];
        for (int i = 0; i < 3; ++i) { d[i] = mag_[i] - MAG_HARD_IRON[i]; }
        for (int i = 0; i < 3; ++i) {
            cal[i] = (MAG_SOFT_IRON[i][0] * d[0]) + (MAG_SOFT_IRON[i][1] * d[1]) + (MAG_SOFT_IRON[i][2] * d[2]);
        }
        toBody(cal, out->mag);
#else
        syntheticMag(out->accel, out->mag);
#endif
        for (int i = 0; i < 3; ++i) {
            if (isnan(out->accel[i]) || isnan(out->gyro[i]) || isnan(out->mag[i])) { return false; }
        }
        return true;
    }

    const char* name() const override { return "BNO08x"; }
    uint32_t selfResets() const override { return resets_; }
    uint32_t reportCount() const override { return events_; }
    uint32_t packetReads() const override { return reads_; }

    bool rawMag(float out[3]) const override {
        if (!have_mag_) { return false; }
        for (int i = 0; i < 3; ++i) { out[i] = mag_[i]; }
        return true;
    }

private:
    static constexpr int kMaxPacketsPerRead = 8;
    static constexpr uint32_t kCatchUpMs = 15U;
    static constexpr uint32_t kStaleMs = 40U;

    static bool setReport(sh2_SensorId_t id, uint32_t interval_us, uint32_t batch_us) {
        sh2_SensorConfig_t c{};
        c.reportInterval_us = interval_us;
        c.batchInterval_us = batch_us;
        return sh2_setSensorConfig(id, &c) == SH2_OK;
    }
    bool enableReports() {
        return setReport(SH2_ACCELEROMETER, IMU_BNO_REPORT_US, IMU_BNO_BATCH_US) &&
               setReport(SH2_GYROSCOPE_CALIBRATED, IMU_BNO_REPORT_US, IMU_BNO_BATCH_US) &&
               ((IMU_USE_MAG == 0) || setReport(SH2_MAGNETIC_FIELD_UNCALIBRATED, IMU_BNO_MAG_REPORT_US, 0U));
    }

    static void onSensor(void* cookie, sh2_SensorEvent_t* ev) {
        auto* self = static_cast<Bno08xImu*>(cookie);
        sh2_SensorValue_t v;
        if (sh2_decodeSensorEvent(&v, ev) != SH2_OK) { return; }
        ++self->events_;
        switch (v.sensorId) {
            case SH2_ACCELEROMETER:
                self->acc_[0] = v.un.accelerometer.x;
                self->acc_[1] = v.un.accelerometer.y;
                self->acc_[2] = v.un.accelerometer.z;
                self->have_acc_ = true;
                self->new_acc_ = true;
                self->fresh_ = true;
                break;
            case SH2_GYROSCOPE_CALIBRATED:
                self->gyr_[0] = v.un.gyroscope.x;
                self->gyr_[1] = v.un.gyroscope.y;
                self->gyr_[2] = v.un.gyroscope.z;
                self->have_gyr_ = true;
                self->new_gyr_ = true;
                self->fresh_ = true;
                break;
            case SH2_MAGNETIC_FIELD_UNCALIBRATED:
                self->mag_[0] = v.un.magneticFieldUncal.x;
                self->mag_[1] = v.un.magneticFieldUncal.y;
                self->mag_[2] = v.un.magneticFieldUncal.z;
                self->have_mag_ = true;
                break;
            default:
                break;
        }
    }

    Adafruit_BNO08x bno_;
    uint32_t resets_ = 0U;
    uint32_t reads_ = 0U;
    uint32_t last_call_ms_ = 0U;
    bool new_acc_ = false;
    bool new_gyr_ = false;
    bool ok_ = false;
    bool sh2_open_ = false;
    uint32_t events_ = 0U;
    bool fresh_ = false;
    uint32_t last_ms_ = 0U;
    bool have_acc_ = false;
    bool have_gyr_ = false;
    bool have_mag_ = false;
    float acc_[3] = {0.0F, 0.0F, 0.0F};
    float gyr_[3] = {0.0F, 0.0F, 0.0F};
    float mag_[3] = {0.0F, 0.0F, 0.0F};
};
#else
constexpr uint8_t REG_STATUS = 0x00U;
constexpr uint8_t REG_OUT_X_MSB = 0x01U;
constexpr uint8_t REG_WHO_AM_I = 0x0DU;
constexpr uint8_t REG_XYZ_DATA_CFG = 0x0EU;
constexpr uint8_t REG_CTRL1 = 0x2AU;
constexpr uint8_t REG_CTRL2 = 0x2BU;
constexpr uint8_t kWhoAmI = 0x1AU;
constexpr uint8_t kCtrl1Active = 0x01U;
constexpr uint8_t kCtrl1LowNoise = 0x04U;
constexpr uint8_t kCtrl1Dr400Hz = 0x01U << 3;
constexpr uint8_t kCtrl2Reset = 0x40U;
constexpr uint8_t kCtrl2HighRes = 0x02U;
constexpr uint8_t kRange4g = 0x01U;
constexpr float kCountsPerG = 2048.0F;

bool writeReg(uint8_t reg, uint8_t val) {
    Wire.beginTransmission(IMU_I2C_ADDR);
    Wire.write(reg);
    Wire.write(val);
    return Wire.endTransmission() == 0;
}

bool readRegs(uint8_t reg, uint8_t* buf, uint8_t n) {
    Wire.beginTransmission(IMU_I2C_ADDR);
    Wire.write(reg);
    if (Wire.endTransmission(false) != 0) { return false; }
    if (Wire.requestFrom(IMU_I2C_ADDR, n) != n) { return false; }
    for (uint8_t i = 0U; i < n; ++i) { buf[i] = static_cast<uint8_t>(Wire.read()); }
    return true;
}

class Mma8451Imu final : public IImu {
public:
    bool begin() override {
        selectMux();
        uint8_t who = 0U;
        if (!readRegs(REG_WHO_AM_I, &who, 1U) || (who != kWhoAmI)) {
            LOGE(TAG, "MMA8451 not found at 0x%02X (mux ch %d), WHO_AM_I 0x%02X", IMU_I2C_ADDR, IMU_MUX_CHANNEL, who);
            return false;
        }
        (void)writeReg(REG_CTRL2, kCtrl2Reset);
        const uint32_t t0 = millis();
        uint8_t c2 = kCtrl2Reset;
        while (((c2 & kCtrl2Reset) != 0U) && ((millis() - t0) <= 50U)) {
            delay(1);
            if (!readRegs(REG_CTRL2, &c2, 1U)) { c2 = kCtrl2Reset; }
        }
        bool ok = writeReg(REG_CTRL1, 0x00U);
        ok = ok && writeReg(REG_XYZ_DATA_CFG, kRange4g);
        ok = ok && writeReg(REG_CTRL2, kCtrl2HighRes);
        ok = ok && writeReg(REG_CTRL1, static_cast<uint8_t>(kCtrl1Dr400Hz | kCtrl1LowNoise | kCtrl1Active));
        if (!ok) {
            LOGE(TAG, "MMA8451 configuration failed");
            return false;
        }
        LOGI(TAG, "MMA8451 up at 0x%02X (mux ch %d), mount {%d,%d,%d}, accelerometer only", IMU_I2C_ADDR,
             IMU_MUX_CHANNEL, IMU_BODY_FROM_CHIP[0], IMU_BODY_FROM_CHIP[1], IMU_BODY_FROM_CHIP[2]);
        ok_ = true;
        return true;
    }

    bool read(ImuReading* out) override {
        if (!ok_) { return false; }
        selectMux();
        uint8_t b[7];
        if (!readRegs(REG_STATUS, b, 7U)) { return false; }
        float f_chip[3];
        for (int i = 0; i < 3; ++i) {
            const int16_t v = static_cast<int16_t>((static_cast<uint16_t>(b[1 + (2 * i)]) << 8) | b[2 + (2 * i)]);
            f_chip[i] = (static_cast<float>(v / 4) / kCountsPerG) * kGravity;
        }
        const float g2 = (f_chip[0] * f_chip[0]) + (f_chip[1] * f_chip[1]) + (f_chip[2] * f_chip[2]);
        if (g2 < 4.0F) { return false; }
        float f_body[3];
        toBody(f_chip, f_body);
        for (int i = 0; i < 3; ++i) {
            out->accel[i] = -f_body[i];
            out->gyro[i] = 0.0F;
        }
        syntheticMag(out->accel, out->mag);
        return true;
    }

    const char* name() const override { return "MMA8451"; }

private:
    bool ok_ = false;
};
#endif
}

IImu& boardImu() {
#if IMU_TYPE == IMU_TYPE_ICM20948
    static Icm20948Imu imu;
#elif IMU_TYPE == IMU_TYPE_BNO08X
    static Bno08xImu imu;
#else
    static Mma8451Imu imu;
#endif
    return imu;
}
#endif
