// Compile-time tunables. Runtime settings live in NVS (src/storage/config_schema.h).
#pragma once

#include <stdint.h>

#ifndef PIVOT_WEB_DEBUG_FORCED
#define PIVOT_WEB_DEBUG_FORCED 0
#endif

// OTA is off: huge_app.csv has a single 3 MB app slot, nothing to update into.
#ifndef PIVOT_OTA
#define PIVOT_OTA 0
#endif

#ifndef PIVOT_WEB_OTA
#define PIVOT_WEB_OTA 0
#endif

#ifndef PIVOT_BENCH
#define PIVOT_BENCH 0
#endif
#ifndef PIVOT_SIM
#define PIVOT_SIM 0
#endif

#ifndef PIVOT_WEB_CONTROL
#define PIVOT_WEB_CONTROL 0
#endif

#ifndef PIVOT_LOG_LEVEL
#define PIVOT_LOG_LEVEL 3
#endif

constexpr uint32_t CONTROL_RATE_HZ        = 200U;
constexpr uint32_t SAMPLE_RATE_HZ         = 100U;
constexpr uint32_t CONTROL_TICKS_PER_SAMPLE = CONTROL_RATE_HZ / SAMPLE_RATE_HZ;
constexpr float    AHRS_GENERATED_PERIOD_S = 0.005F;
static_assert(CONTROL_RATE_HZ % SAMPLE_RATE_HZ == 0U, "sample rate must divide control rate");
static_assert(CONTROL_RATE_HZ == 200U,
              "pivot_ahrs is generated for 200 Hz; regenerate it before changing CONTROL_RATE_HZ");
// The control core (src/bench) runs everything at BENCH_RATE_HZ: sensor task, control tick,
// AHRS (period set to 10 ms) and ADRC. CONTROL_RATE_HZ above is a leftover (static_asserts only).
constexpr uint32_t BENCH_RATE_HZ          = 100U;

constexpr uint32_t NET_TICK_MS            = 10U;
constexpr uint32_t WEB_PUSH_HZ_IDLE       = 20U;
constexpr uint32_t WEB_PUSH_HZ_STREAMING  = 5U;

#ifndef LIVE_SAMPLES_PER_PACKET
#define LIVE_SAMPLES_PER_PACKET 5
#endif
#ifndef PIVOT_POWER_CYCLE_RESET
#define PIVOT_POWER_CYCLE_RESET 1
#endif

constexpr uint32_t RING_BUFFER_SAMPLES    = 1000U;  // 10 s at 100 Hz, 28 KB (TLS needs the heap)
constexpr uint32_t RING_BUFFER_BLOCKS     = 4U;
static_assert(RING_BUFFER_SAMPLES % RING_BUFFER_BLOCKS == 0U, "ring blocks must divide evenly");
constexpr uint32_t SAMPLE_QUEUE_DEPTH     = 200U;
constexpr uint32_t COMMAND_QUEUE_DEPTH    = 8U;
constexpr uint32_t EVENT_QUEUE_DEPTH      = 16U;
constexpr uint32_t EVENT_MAX_PAYLOAD      = 32U;
constexpr uint32_t MAX_BATCH_SAMPLES      = 500U;
constexpr uint16_t DEFAULT_BATCH_INTERVAL_MS = 2000U;
constexpr uint32_t CMD_DEDUP_ENTRIES      = 64U;

constexpr uint16_t DEFAULT_UDP_PORT       = 9000U;
constexpr uint16_t DEFAULT_TCP_PORT       = 9001U;
constexpr uint32_t GATEWAY_IDLE_TIMEOUT_MS = 15000U;
constexpr uint32_t GATEWAY_HELLO_TIMEOUT_MS = 10000U;
constexpr uint32_t RECONNECT_BACKOFF_MIN_MS = 500U;
constexpr uint32_t RECONNECT_BACKOFF_MAX_MS = 5000U;
constexpr uint32_t GATEWAY_CONNECT_TIMEOUT_MS = 10000U;
constexpr uint32_t GATEWAY_RX_BUFFER      = 600U;
// Secure (default): TLS checked against ESP-IDF's CA roots for TLS_SERVER_NAME, LIVE AES-256-GCM.
// Plain: TCP, LIVE HMAC, HELLO flag BENCH. Switched on the page (NVS "net_secure").
constexpr const char* TLS_SERVER_NAME    = "pivot.donatotvos.com";
constexpr bool     NET_SECURE_DEFAULT    = true;
constexpr const char* SNTP_SERVER_1      = "pool.ntp.org";
constexpr const char* SNTP_SERVER_2      = "time.google.com";
constexpr uint32_t SNTP_WAIT_MS          = 15000U;
constexpr uint32_t WIFI_CONNECT_TIMEOUT_MS = 20000U;
constexpr const char* MDNS_HOSTNAME     = "pivot";
constexpr uint32_t OTA_URL_MAX            = 256U;
constexpr uint32_t POWER_CYCLE_RESET_COUNT = 3U;
constexpr uint32_t POWER_CYCLE_WINDOW_MS  = 10000U;
constexpr const char* BLE_PROV_POP        = "pivot-pop";  // TODO: per-device PoP (label/QR)
constexpr const char* BLE_PROV_ENDPOINT   = "pivot-config";
constexpr uint32_t BLE_PROV_LINGER_MS     = 15000U;
constexpr uint32_t BLE_START_RETRY_MS     = 5000U;

constexpr uint32_t I2C_FREQ_HZ            = 400000U;
constexpr uint8_t  TCA9548A_ADDR          = 0x70U;
constexpr uint8_t  NAU7802_ADDR           = 0x2AU;
// Order FL, FR, BL, BR. As wired: FL = ch3, FR = ch1, BL = ch2, BR = ch0.
constexpr uint8_t  LOAD_CELL_MUX_CHANNEL[4] = {3U, 1U, 2U, 0U};
// Only BR counts down under load.
constexpr int8_t   LOAD_CELL_SIGN[4] = {1, 1, 1, -1};
constexpr int32_t  NAU7802_SATURATION_COUNTS = 8300000;
constexpr uint32_t LOAD_CELL_TIMEOUT_MS   = 100U;
constexpr float    DEFAULT_LC_SCALE_COUNTS_PER_KG = 20000.0F;
constexpr float    DEFAULT_LC_SCALE[4] = {43809.0F, 42096.0F, 44131.0F, 46007.0F};
constexpr float    DEFAULT_LC_TARE[4] = {-40731.0F, -124009.0F, -96770.0F, -153814.0F};
// Bump when channels or signs change: tare / scale saved under another version are ignored.
constexpr uint8_t  LC_CAL_VERSION = 4U;

// IMU: BNO08x at 0x4A on mux channel 4. The ICM-20948 and MMA8451 drivers are kept for older parts.
#define IMU_TYPE_MMA8451  1
#define IMU_TYPE_ICM20948 2
#define IMU_TYPE_BNO08X   3
#ifndef IMU_TYPE
#define IMU_TYPE IMU_TYPE_BNO08X
#endif
#if IMU_TYPE == IMU_TYPE_MMA8451
constexpr uint8_t  IMU_I2C_ADDR           = 0x1DU;
#elif IMU_TYPE == IMU_TYPE_ICM20948
constexpr uint8_t  IMU_I2C_ADDR           = 0x69U;
#else
constexpr uint8_t  IMU_I2C_ADDR           = 0x4AU;
#endif
constexpr int8_t   IMU_MUX_CHANNEL        = 4;
#if IMU_TYPE == IMU_TYPE_MMA8451
constexpr float    IMU_TILT_TAU_S         = 0.03F;
#else
constexpr float    IMU_TILT_TAU_S         = 0.5F;
#endif
// BNO08x report intervals. Bench 100 Hz: accel and gyro are separate ~1.5 ms SHTP packets and
// 200 Hz overloaded the bus (the hub reset itself). The control core reads at 100 Hz in both builds.
#if PIVOT_BENCH
constexpr uint32_t IMU_BNO_REPORT_US      = 10000U;
#else
constexpr uint32_t IMU_BNO_REPORT_US      = 5000U;
#endif
constexpr uint32_t IMU_BNO_MAG_REPORT_US  = 50000U;
constexpr uint32_t IMU_BNO_BATCH_US       = 0U;
constexpr int8_t   IMU_BODY_FROM_CHIP[3]  = {+1, -2, -3};
constexpr uint8_t  IMU_GYRO_RATE_DIV      = 4U;
constexpr uint16_t IMU_ACCEL_RATE_DIV     = 4U;
// 0: synthetic mag from the accelerometer (roll / pitch unaffected, yaw drifts).
// 1: the real mag, with the calibration below measured on the assembled board.
#ifndef IMU_USE_MAG
#define IMU_USE_MAG 0
#endif
constexpr float    MAG_HARD_IRON[3]       = {0.0F, 0.0F, 0.0F};
constexpr float    MAG_SOFT_IRON[3][3]    = {{1.0F, 0.0F, 0.0F}, {0.0F, 1.0F, 0.0F}, {0.0F, 0.0F, 1.0F}};

constexpr float    MAX_TILT_DEG           = 3.0F;
constexpr float    HALF_SPAN_MM           = 200.0F;
constexpr float    PRESENCE_THRESHOLD_KG  = 15.0F;
constexpr uint32_t BODY_WEIGHT_AVG_MS     = 2000U;
constexpr uint32_t AHRS_SETTLE_TICKS      = 200U;
constexpr float    ACTUATOR_MAX_SLEW_PER_S = 2.0F;

#define ACT_DRIVER_DFR0601 1
#define ACT_DRIVER_IBT2    2
#ifndef ACT_DRIVER
#define ACT_DRIVER ACT_DRIVER_DFR0601
#endif
constexpr float    ACT_SUPPLY_V           = 24.0F;
constexpr float    ACT_VOLT_CAP           = 24.0F;   // |u| = 1 -> this many volts. The actuators need more than 12 V to move
constexpr float    ACT_DEADBAND_V         = 0.0F;
constexpr uint32_t ACT_PWM_HZ             = 20000U;
constexpr uint8_t  ACT_PWM_BITS           = 10U;
constexpr float    ACT_MM_PER_COUNT       = 99.94F / 3228.0F;
constexpr int32_t  ACT_STROKE_COUNTS      = 3228;
constexpr int32_t  ACT_SOFT_LIMIT_COUNTS  = 1300;
constexpr uint32_t ACT_ENC_GLITCH_NS      = 10000U;
constexpr float    ACT_STALL_V            = 6.0F;
constexpr uint32_t ACT_STALL_MS           = 500U;
constexpr uint32_t ACT_WATCHDOG_MS        = 100U;
constexpr uint32_t ACT_REVERSE_DEAD_MS    = 50U;
constexpr float    ACT_HOME_V             = 24.0F;
constexpr uint32_t ACT_HOME_STILL_MS      = 500U;
constexpr uint32_t ACT_HOME_TIMEOUT_MS    = 20000U;

// Axis mapping, printed by the page's jog test. Flipping ACT_MOTOR_SIGN also needs ACT_ENC_SIGN
// and ACT_*_DIR flipped. As mounted: IMU pitch + = LEFT side down, roll + = BACK down.
constexpr int8_t   ACT_MOTOR_SIGN[2]      = {+1, +1};
constexpr uint8_t  ACT_ROLL_CHANNEL       = 2U;
constexpr int8_t   ACT_ROLL_DIR           = -1;
constexpr int8_t   ACT_PITCH_DIR          = -1;
constexpr int8_t   ACT_ENC_SIGN[2]        = {+1, +1};
#if PIVOT_SIM
constexpr float    ACT_ROLL_COUNTS_PER_DEG  = 1000.0F;
constexpr float    ACT_PITCH_COUNTS_PER_DEG = 1000.0F;
#else
constexpr float    ACT_ROLL_COUNTS_PER_DEG  = 113.0F;
constexpr float    ACT_PITCH_COUNTS_PER_DEG = 113.0F;
#endif
constexpr uint32_t ACT_JOG_DEADMAN_MS     = 300U;

// Homing (bench_io.cpp): from a hand-levelled platform, tilt each side to its target (IMU) and
// record the encoder counts there as the limits.
constexpr float    HOMING_MAX_TILT_DEG    = 3.0F;
constexpr float    HOMING_MAX_TILT_LIMIT_DEG = 10.0F;
constexpr float    HOMING_MIN_CMD         = 0.55F;
constexpr uint32_t HOMING_SETTLE_MS       = 1000U;
constexpr uint32_t HOMING_MOVE_TIMEOUT_MS = 15000U;
constexpr int32_t  HOMING_POS_TOL_COUNTS  = 10;
constexpr int32_t  HOMING_FULL_ERR_COUNTS = 100;
constexpr int32_t  HOMING_MIN_TRAVEL_COUNTS = 20;
constexpr uint32_t HOMING_IMU_LOST_MS     = 100U;
// Custom homing (page Home, server CALIBRATE): a1 + 4 deg, a1 - 2 deg, a2 - 4 deg, a2 + 3.5 deg.
// Follow and the session stay inside these per-side tilts.
constexpr float    HOMING_CUSTOM_DEG[4]   = {4.0F, 2.0F, 4.0F, 3.5F};

// ADRC_B0 = tilt rate at full command [rad/s] = actuator speed at ACT_VOLT_CAP [mm/s] / lever arm [mm].
// 20 is a placeholder far above the real actuators. TODO: tune on the rig.
constexpr float    ADRC_B0                = 20.0F;
constexpr float    ADRC_WC                = 8.0F;
constexpr float    ADRC_WO                = 40.0F;
constexpr float    ADRC_UMAX              = 1.0F;

constexpr float    BALANCE_TILT_DEG_PER_MM = 0.05F;
// The board tilts TOWARD the CoP (right of centre -> right side down).

#ifndef PASSIVE_FOLLOW_COP
#define PASSIVE_FOLLOW_COP 1
#endif
constexpr float    PASSIVE_TILT_DEG_PER_MM = 0.02F;

constexpr float    FOLLOW_MIN_TOTAL_KG    = 4.0F;
constexpr float    FOLLOW_OFF_TOTAL_KG    = 2.0F;
constexpr uint32_t FOLLOW_OFF_MS          = 300U;
constexpr float    FOLLOW_GAIN_MAX_DEG_PER_MM = 0.2F;
// Actuator 1 "+" = right side down, actuator 2 "+" = front down (checked 2026-12-15).
constexpr int8_t   FOLLOW_CH_SIGN[2]      = {1, 1};

constexpr float    SESSION_UMAX_BY_LEVEL[6] = {0.6F, 0.6F, 0.7F, 0.8F, 0.9F, 1.0F};
// ACTIVE: each cell reads kg + offset * body weight and the board follows that CoP, so the
// person leans against the offsets. Hold zone: 0 V within ENTER deg of the target until the
// error passes EXIT deg (the actuators do not move below ~12 V).
constexpr float    ADRC_HOLD_ENTER_DEG    = 0.3F;
constexpr float    ADRC_HOLD_EXIT_DEG     = 0.6F;
constexpr float    SESSION_HOME_SPEED     = 0.6F;
constexpr uint32_t SELF_TEST_TIMEOUT_MS   = 8000U;
constexpr uint32_t SAFETY_IMU_TIMEOUT_MS  = 1500U;
constexpr uint32_t SAFETY_LC_TIMEOUT_MS   = 500U;

// Safety thresholds: placeholders.
constexpr float    SAFETY_TILT_FAULT_DEG  = 6.0F;
constexpr float    SAFETY_MAX_TOTAL_KG    = 250.0F;
constexpr float    SAFETY_MIN_TOTAL_KG    = -10.0F;
constexpr uint32_t SAFETY_MAX_OVERRUNS    = 10U;
constexpr uint32_t IMU_TIMEOUT_MS         = 50U;

constexpr uint32_t CAL_TARE_SAMPLES       = 200U;
constexpr uint32_t CAL_IMU_SAMPLES        = 200U;
constexpr float    CAL_MIN_CELL_SPAN_COUNTS = 2.0F;
constexpr float    CAL_IMU_MAX_LEVEL_DEG  = 5.0F;
constexpr uint32_t CAL_HOME_SETTLE_MS     = 500U;
constexpr uint32_t CAL_SWEEP_DURATION_MS  = 20000U;
constexpr uint32_t CAL_SIDE_HOLD_MS       = 2500U;
#ifndef CAL_SWEEP_USE_ADRC
#define CAL_SWEEP_USE_ADRC 0
#endif
constexpr float    CAL_POS_FULL_SPEED_DEG = 1.5F;
constexpr uint32_t CAL_SWEEP_BINS         = 36U;
constexpr float    CAL_RETURN_TOL_DEG     = 0.2F;
constexpr uint32_t CAL_RETURN_TIMEOUT_MS  = 5000U;

constexpr int      CORE_NET               = 0;
constexpr int      CORE_CONTROL           = 1;
constexpr uint32_t CONTROL_TASK_STACK     = 8192U;
constexpr uint32_t NET_TASK_STACK         = 10240U;
constexpr uint32_t OTA_TASK_STACK         = 8192U;
constexpr uint32_t CONTROL_TASK_PRIO      = 20U;
constexpr uint32_t NET_TASK_PRIO          = 10U;
constexpr uint32_t OTA_TASK_PRIO          = 5U;
