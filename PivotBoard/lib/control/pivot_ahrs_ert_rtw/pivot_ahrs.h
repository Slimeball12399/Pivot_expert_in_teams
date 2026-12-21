/*
 * Academic License - for use in teaching, academic research, and meeting
 * course requirements at degree granting institutions only.  Not for
 * government, commercial, or other organizational use.
 *
 * File: pivot_ahrs.h
 *
 * Code generated for Simulink model 'pivot_ahrs'.
 *
 * Model version                  : 1.1
 * Simulink Coder version         : 26.1 (R2026a) 20-Nov-2025
 * C/C++ source code generated on : Fri Nov  6 23:17:15 2026
 *
 * Target selection: ert.tlc
 * Embedded hardware selection: Custom Processor->Custom Processor
 * Code generation objectives: Unspecified
 * Validation result: Not run
 */

#ifndef pivot_ahrs_h_
#define pivot_ahrs_h_
#ifndef pivot_ahrs_COMMON_INCLUDES_
#define pivot_ahrs_COMMON_INCLUDES_
#include "rtwtypes.h"
#include "math.h"
#endif                                 /* pivot_ahrs_COMMON_INCLUDES_ */

/* Macros for accessing real-time model data structure */
#ifndef rtmGetErrorStatus
#define rtmGetErrorStatus(rtm)         ((rtm)->errorStatus)
#endif

#ifndef rtmSetErrorStatus
#define rtmSetErrorStatus(rtm, val)    ((rtm)->errorStatus = (val))
#endif

/* Forward declaration for rtModel */
typedef struct tag_RTM_pivot_ahrs_T RT_MODEL_pivot_ahrs_T;

/* Custom Type definition for MATLAB Function: '<Root>/AHRS_euler' */
#ifndef struct_tag_x0Pf112fqOjrWwtjJwjSZE
#define struct_tag_x0Pf112fqOjrWwtjJwjSZE

struct tag_x0Pf112fqOjrWwtjJwjSZE
{
  real32_T a;
  real32_T b;
  real32_T c;
  real32_T d;
};

#endif                                 /* struct_tag_x0Pf112fqOjrWwtjJwjSZE */

#ifndef typedef_quaternion_pivot_ahrs_T
#define typedef_quaternion_pivot_ahrs_T

typedef struct tag_x0Pf112fqOjrWwtjJwjSZE quaternion_pivot_ahrs_T;

#endif                                 /* typedef_quaternion_pivot_ahrs_T */

#ifndef struct_tag_rE0p9RRszDGqA6Mm8JUyIH
#define struct_tag_rE0p9RRszDGqA6Mm8JUyIH

struct tag_rE0p9RRszDGqA6Mm8JUyIH
{
  int32_T __dummy;
};

#endif                                 /* struct_tag_rE0p9RRszDGqA6Mm8JUyIH */

#ifndef typedef_fusion_internal_frames_NED_pi_T
#define typedef_fusion_internal_frames_NED_pi_T

typedef struct tag_rE0p9RRszDGqA6Mm8JUyIH fusion_internal_frames_NED_pi_T;

#endif                             /* typedef_fusion_internal_frames_NED_pi_T */

#ifndef struct_tag_hgB9eDKPl32jn50d9nOO1C
#define struct_tag_hgB9eDKPl32jn50d9nOO1C

struct tag_hgB9eDKPl32jn50d9nOO1C
{
  uint32_T f1[8];
};

#endif                                 /* struct_tag_hgB9eDKPl32jn50d9nOO1C */

#ifndef typedef_cell_wrap_3_pivot_ahrs_T
#define typedef_cell_wrap_3_pivot_ahrs_T

typedef struct tag_hgB9eDKPl32jn50d9nOO1C cell_wrap_3_pivot_ahrs_T;

#endif                                 /* typedef_cell_wrap_3_pivot_ahrs_T */

#ifndef struct_tag_E5FnZISC7UtPipA8w0pOPD
#define struct_tag_E5FnZISC7UtPipA8w0pOPD

struct tag_E5FnZISC7UtPipA8w0pOPD
{
  int32_T isInitialized;
  boolean_T TunablePropsChanged;
  cell_wrap_3_pivot_ahrs_T inputVarSize[3];
  real_T AccelerometerNoise;
  real_T GyroscopeNoise;
  real_T GyroscopeDriftNoise;
  real_T LinearAccelerationNoise;
  real_T LinearAccelerationDecayFactor;
  real32_T pQw[144];
  real32_T pQv[36];
  quaternion_pivot_ahrs_T pOrientPost;
  boolean_T pFirstTime;
  fusion_internal_frames_NED_pi_T pRefSys;
  real32_T pSensorPeriod;
  real32_T pKalmanPeriod;
  real32_T pGyroOffset[3];
  real32_T pLinAccelPost[3];
  real32_T pInputPrototype[3];
  real_T MagnetometerNoise;
  real_T MagneticDisturbanceNoise;
  real_T MagneticDisturbanceDecayFactor;
  real_T ExpectedMagneticFieldStrength;
  real32_T pMagVec[3];
  real32_T pInclinationLimit;
};

#endif                                 /* struct_tag_E5FnZISC7UtPipA8w0pOPD */

#ifndef typedef_ahrsfilter_pivot_ahrs_T
#define typedef_ahrsfilter_pivot_ahrs_T

typedef struct tag_E5FnZISC7UtPipA8w0pOPD ahrsfilter_pivot_ahrs_T;

#endif                                 /* typedef_ahrsfilter_pivot_ahrs_T */

/* Block states (default storage) for system '<Root>' */
typedef struct {
  ahrsfilter_pivot_ahrs_T F;           /* '<Root>/AHRS_euler' */
  boolean_T F_not_empty;               /* '<Root>/AHRS_euler' */
} DW_pivot_ahrs_T;

/* External inputs (root inport signals with default storage) */
typedef struct {
  real32_T accel[3];                   /* '<Root>/accel' */
  real32_T gyro[3];                    /* '<Root>/gyro' */
  real32_T mag[3];                     /* '<Root>/mag' */
} ExtU_pivot_ahrs_T;

/* External outputs (root outports fed by signals with default storage) */
typedef struct {
  real32_T euler[3];                   /* '<Root>/euler' */
  real32_T angvel[3];                  /* '<Root>/angvel' */
} ExtY_pivot_ahrs_T;

/* Real-time Model Data Structure */
struct tag_RTM_pivot_ahrs_T {
  const char_T * volatile errorStatus;
};

/* Block states (default storage) */
extern DW_pivot_ahrs_T pivot_ahrs_DW;

/* External inputs (root inport signals with default storage) */
extern ExtU_pivot_ahrs_T pivot_ahrs_U;

/* External outputs (root outports fed by signals with default storage) */
extern ExtY_pivot_ahrs_T pivot_ahrs_Y;

/* Model entry point functions */
extern void pivot_ahrs_initialize(void);
extern void pivot_ahrs_step(void);

/* Real-time Model object */
extern RT_MODEL_pivot_ahrs_T *const pivot_ahrs_M;

/*-
 * The generated code includes comments that allow you to trace directly
 * back to the appropriate location in the model.  The basic format
 * is <system>/block_name, where system is the system number (uniquely
 * assigned by Simulink) and block_name is the name of the block.
 *
 * Use the MATLAB hilite_system command to trace the generated code back
 * to the model.  For example,
 *
 * hilite_system('<S3>')    - opens system 3
 * hilite_system('<S3>/Kp') - opens and selects block Kp which resides in S3
 *
 * Here is the system hierarchy for this model
 *
 * '<Root>' : 'pivot_ahrs'
 * '<S1>'   : 'pivot_ahrs/AHRS_euler'
 */
#endif                                 /* pivot_ahrs_h_ */

/*
 * File trailer for generated code.
 *
 * [EOF]
 */
