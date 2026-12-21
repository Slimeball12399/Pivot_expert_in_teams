/*
 * main_loop_example.c
 *
 * Example control loop: drive 2 actuators (roll axis + pitch axis of the
 * pivot) using the generated AHRS model for attitude estimation and the
 * generated ADRC model for per-axis control.
 *
 * Uses the Embedded Coder output already in this folder:
 *   pivot_ahrs_ert_rtw/pivot_ahrs.{c,h}  -> attitude estimation (Kalman AHRS)
 *   pivot_adrc_ert_rtw/pivot_adrc.{c,h}  -> 1st-order ADRC (ESO + P law + sat)
 *
 * Data flow, once per tick (200 Hz):
 *
 *   IMU (accel, gyro, mag) --> pivot_ahrs_step() --> euler[roll,pitch,yaw]
 *                                                        |
 *        setpoint_roll  --> ADRC (axis 0) <-- roll ------+
 *        setpoint_pitch --> ADRC (axis 1) <-- pitch -----+
 *                              |                 |
 *                         actuator 0         actuator 1
 *
 * Everything prefixed hw_ is a hardware stub: replace it with your
 * board's drivers (I2C/SPI IMU, PWM/DAC motor driver, timer).
 */

#include <math.h>
#include <string.h>
#include "pivot_ahrs.h"
#include "pivot_adrc.h"

/* ------------------------------------------------------------------------ */
/* Timing                                                                   */
/* ------------------------------------------------------------------------ */

/* The AHRS was generated with pSensorPeriod = 0.005 s (see pivot_ahrs.c),
 * so the loop MUST run at 200 Hz. If you call pivot_ahrs_step() at another
 * rate, the gyro integration inside the Kalman filter will be wrong and the
 * angles will drift / lag. Change the rate in the Simulink model and
 * regenerate if you need something different. */
#define LOOP_TS_S        0.005f        /* 200 Hz */

#define NUM_AXES         2
#define AXIS_ROLL        0             /* actuator 0 corrects roll  */
#define AXIS_PITCH       1             /* actuator 1 corrects pitch */

#define DEG2RAD(d)       ((d) * 0.017453292519943295f)

/* Safety: if the platform tilts beyond this, cut the actuators. */
#define TILT_LIMIT_RAD   DEG2RAD(45.0f)

/* ------------------------------------------------------------------------ */
/* Hardware stubs - replace with real drivers                                */
/* ------------------------------------------------------------------------ */

/* Units expected by pivot_ahrs (MATLAB ahrsfilter conventions, NED frame):
 *   accel : m/s^2
 *   gyro  : rad/s
 *   mag   : microtesla (uT)
 * Axes must be expressed in the sensor body frame with x-forward, y-right,
 * z-down. If your IMU chip uses a different orientation, remap/negate the
 * axes here, NOT in the control code. Sanity check: with the pivot sitting
 * flat and still, roll and pitch must read ~0 rad. */
static void hw_imu_read(float accel[3], float gyro[3], float mag[3])
{
    /* TODO: read sensor registers, scale to SI units, remap axes */
    accel[0] = 0.0f; accel[1] = 0.0f; accel[2] = 9.81f;
    gyro[0]  = 0.0f; gyro[1]  = 0.0f; gyro[2]  = 0.0f;
    mag[0]   = 27.5f; mag[1]  = 0.0f; mag[2]   = 40.0f;
}

/* cmd is the ADRC output u, already clamped to [-Umax, +Umax].
 * Map it to whatever the driver wants (PWM duty, DAC volts, step rate...). */
static void hw_actuator_write(int axis, float cmd)
{
    (void)axis; (void)cmd;             /* TODO: e.g. pwm_set(axis, cmd) */
}

/* Block until the next 5 ms tick (hardware timer interrupt flag, RTOS
 * vTaskDelayUntil, etc.). Using "wait for tick" rather than "sleep 5 ms"
 * keeps the period fixed even if the loop body takes variable time. */
static void hw_wait_for_tick(void) { /* TODO */ }

/* Setpoints - here constant (hold level). Could come from UART, a
 * trajectory generator, a joystick... Units: radians, same as AHRS output. */
static float hw_get_setpoint(int axis) { (void)axis; return 0.0f; }

/* ------------------------------------------------------------------------ */
/* Per-axis ADRC state                                                      */
/* ------------------------------------------------------------------------ */

/* IMPORTANT: the generated ADRC is a *singleton*. Its observer state
 * (x1 = estimated angle, x2 = estimated total disturbance) lives in ONE
 * global: pivot_adrc_DW. Calling pivot_adrc_step() for axis 0 and then
 * axis 1 without care would make both axes share one observer -> wrong.
 *
 * Fix used here: keep a private copy of the state + tuning for each axis,
 * and swap it into the model's globals right before each step, then copy
 * it back out afterwards. (Alternative: regenerate the model with
 * "Code interface packaging = Reusable function" so each instance gets its
 * own RT_MODEL struct.) */
typedef struct {
    DW_pivot_adrc_T   state;   /* x1, x2 - must persist between ticks      */
    ExtU_pivot_adrc_T in;      /* inputs + tuning for this axis            */
} AdrcAxis;

static AdrcAxis g_axis[NUM_AXES];

/* Tuning. ADRC model being controlled per axis:
 *     d(angle)/dt = b0 * u + f        (f = everything we don't model)
 * - b0      : rough plant gain, rad/s per unit of u. Only needs to be
 *             within ~x2 of the truth; the ESO absorbs the rest into f.
 * - Kp      : closed-loop bandwidth wc [rad/s]. Higher = faster but more
 *             noise and more actuator effort.
 * - lambda1, lambda2 : ESO gains. Standard bandwidth parameterisation:
 *             wo = 3..10 * wc,  lambda1 = 2*wo,  lambda2 = wo^2.
 *             The observer must be faster than the controller.
 *             Also keep wo * Ts well below 1 (here 0.25) or the
 *             discrete Euler observer goes unstable.
 * - Umax    : actuator saturation. The model feeds the *saturated* u
 *             back into the ESO, so there is no integrator windup. */
static void adrc_axis_init(AdrcAxis *ax, float b0, float wc, float wo,
                           float umax)
{
    memset(ax, 0, sizeof(*ax));        /* x1 = x2 = 0 */
    ax->in.b0      = b0;
    ax->in.Kp      = wc;
    ax->in.lambda1 = 2.0f * wo;
    ax->in.lambda2 = wo * wo;
    ax->in.Ts      = LOOP_TS_S;
    ax->in.Umax    = umax;
}

/* Run one ADRC step for one axis and return the actuator command. */
static float adrc_axis_step(AdrcAxis *ax, float setpoint, float measured)
{
    ax->in.r = setpoint;               /* reference angle [rad]            */
    ax->in.y = measured;               /* angle from AHRS  [rad]           */

    /* 1. Load this axis's state + inputs into the generated globals.      */
    pivot_adrc_DW = ax->state;
    pivot_adrc_U  = ax->in;

    /* 2. Generated step does, in order:
     *      u = ((r - x1) * Kp - x2) / b0     control law + disturbance
     *                                         rejection (subtract x2)
     *      u = clamp(u, -Umax, Umax)          saturation
     *      e = y - x1                         observer error
     *      x1 += (b0*u + x2 + lambda1*e)*Ts   ESO update (angle)
     *      x2 += lambda2*e*Ts                 ESO update (disturbance)    */
    pivot_adrc_step();

    /* 3. Save the updated observer state back for the next tick.          */
    ax->state = pivot_adrc_DW;

    return pivot_adrc_Y.u;
}

/* Seed the observer with the current measured angle so x1 doesn't start
 * at 0 while the pivot is actually tilted - avoids a kick at start-up. */
static void adrc_axis_seed(AdrcAxis *ax, float measured)
{
    ax->state.x1 = measured;
    ax->state.x2 = 0.0f;
}

/* ------------------------------------------------------------------------ */
/* AHRS helper                                                              */
/* ------------------------------------------------------------------------ */

/* Read the IMU and run one AHRS update.
 * Outputs (pivot_ahrs_Y), all in radians, NED convention:
 *   euler[0] = roll  (about x)   -> used by actuator 0
 *   euler[1] = pitch (about y)   -> used by actuator 1
 *   euler[2] = yaw   (about z)   -> not controlled here
 *   angvel[] = bias-corrected body rates [rad/s] (handy for logging or a
 *              future rate/damping term)                                 */
static void ahrs_update(void)
{
    hw_imu_read(pivot_ahrs_U.accel, pivot_ahrs_U.gyro, pivot_ahrs_U.mag);
    pivot_ahrs_step();
}

/* ------------------------------------------------------------------------ */
/* Main                                                                     */
/* ------------------------------------------------------------------------ */

int main(void)
{
    int i;

    /* --- 1. Initialise generated models ---------------------------------
     * Both are no-ops in this build, but always call them: a model change
     * could add init code and you'd silently skip it otherwise. The AHRS
     * Kalman filter sets itself up on the first pivot_ahrs_step() call. */
    pivot_ahrs_initialize();
    pivot_adrc_initialize();

    /* --- 2. Per-axis tuning (example numbers - tune on your rig) -------- */
    /*                    b0     wc     wo     Umax                         */
    adrc_axis_init(&g_axis[AXIS_ROLL],  20.0f, 8.0f, 40.0f, 1.0f);
    adrc_axis_init(&g_axis[AXIS_PITCH], 20.0f, 8.0f, 40.0f, 1.0f);

    /* --- 3. Let the AHRS converge before closing the loop ---------------
     * The Kalman filter starts from an accel/mag-based guess and needs a
     * moment to settle and estimate gyro bias. Run it ~1 s with actuators
     * off; keep the pivot still during this time. */
    for (i = 0; i < 200; i++) {
        hw_wait_for_tick();
        ahrs_update();
        hw_actuator_write(AXIS_ROLL,  0.0f);
        hw_actuator_write(AXIS_PITCH, 0.0f);
    }

    /* Start each observer at the real current angle. */
    adrc_axis_seed(&g_axis[AXIS_ROLL],  pivot_ahrs_Y.euler[0]);
    adrc_axis_seed(&g_axis[AXIS_PITCH], pivot_ahrs_Y.euler[1]);

    /* --- 4. Real-time control loop (200 Hz) ----------------------------- */
    for (;;) {
        float roll, pitch, u_roll, u_pitch;

        /* (a) Wait for the period boundary FIRST so sensor sampling
         *     happens at a regular instant -> consistent Ts for both the
         *     AHRS and the ESO. */
        hw_wait_for_tick();

        /* (b) Attitude estimation: sensors -> quaternion -> Euler. */
        ahrs_update();
        roll  = pivot_ahrs_Y.euler[0];
        pitch = pivot_ahrs_Y.euler[1];

        /* (c) Safety interlock: estimate is NaN (bad sensor data) or tilt
         *     is out of range -> stop the motors and hold here. Re-seed
         *     the observers so they don't resume with stale state. */
        if (isnan(roll) || isnan(pitch) ||
            fabsf(roll) > TILT_LIMIT_RAD || fabsf(pitch) > TILT_LIMIT_RAD) {
            hw_actuator_write(AXIS_ROLL,  0.0f);
            hw_actuator_write(AXIS_PITCH, 0.0f);
            if (!isnan(roll))  adrc_axis_seed(&g_axis[AXIS_ROLL],  roll);
            if (!isnan(pitch)) adrc_axis_seed(&g_axis[AXIS_PITCH], pitch);
            continue;
        }

        /* (d) Control: one independent ADRC per axis. Cross-coupling
         *     between axes (e.g. roll motion disturbing pitch) is not
         *     modelled - each ESO lumps it into its own disturbance x2
         *     and cancels it. That's the main appeal of ADRC here. */
        u_roll  = adrc_axis_step(&g_axis[AXIS_ROLL],
                                 hw_get_setpoint(AXIS_ROLL),  roll);
        u_pitch = adrc_axis_step(&g_axis[AXIS_PITCH],
                                 hw_get_setpoint(AXIS_PITCH), pitch);

        /* (e) Drive the actuators. If an axis moves the WRONG way, flip
         *     the sign of b0 for that axis (or swap motor wires) - don't
         *     negate u here, the ESO must see the same sign the plant
         *     does. */
        hw_actuator_write(AXIS_ROLL,  u_roll);
        hw_actuator_write(AXIS_PITCH, u_pitch);

        /* (f) Optional: log roll, pitch, u_*, g_axis[*].state.x2 to tune.
         *     x2 tells you how big the unmodelled disturbance is; if it
         *     grows steadily, b0 is likely far off. */
    }

    /* not reached */
    return 0;
}
