/*
 * Academic License - for use in teaching, academic research, and meeting
 * course requirements at degree granting institutions only.  Not for
 * government, commercial, or other organizational use.
 *
 * File: pivot_adrc.h
 *
 * Code generated for Simulink model 'pivot_adrc'.
 *
 * Model version                  : 1.1
 * Simulink Coder version         : 26.1 (R2026a) 20-Nov-2025
 * C/C++ source code generated on : Fri Nov  6 23:00:50 2026
 *
 * Target selection: ert.tlc
 * Embedded hardware selection: Custom Processor->Custom Processor
 * Code generation objectives: Unspecified
 * Validation result: Not run
 */

#ifndef pivot_adrc_h_
#define pivot_adrc_h_
#ifndef pivot_adrc_COMMON_INCLUDES_
#define pivot_adrc_COMMON_INCLUDES_
#include "rtwtypes.h"
#endif                                 /* pivot_adrc_COMMON_INCLUDES_ */

/* Macros for accessing real-time model data structure */
#ifndef rtmGetErrorStatus
#define rtmGetErrorStatus(rtm)         ((rtm)->errorStatus)
#endif

#ifndef rtmSetErrorStatus
#define rtmSetErrorStatus(rtm, val)    ((rtm)->errorStatus = (val))
#endif

/* Forward declaration for rtModel */
typedef struct tag_RTM_pivot_adrc_T RT_MODEL_pivot_adrc_T;

/* Block states (default storage) for system '<Root>' */
typedef struct {
  real32_T x1;                         /* '<Root>/ESO' */
  real32_T x2;                         /* '<Root>/ESO' */
} DW_pivot_adrc_T;

/* External inputs (root inport signals with default storage) */
typedef struct {
  real32_T r;                          /* '<Root>/r' */
  real32_T y;                          /* '<Root>/y' */
  real32_T Kp;                         /* '<Root>/Kp' */
  real32_T b0;                         /* '<Root>/b0' */
  real32_T lambda1;                    /* '<Root>/lambda1' */
  real32_T lambda2;                    /* '<Root>/lambda2' */
  real32_T Ts;                         /* '<Root>/Ts' */
  real32_T Umax;                       /* '<Root>/Umax' */
} ExtU_pivot_adrc_T;

/* External outputs (root outports fed by signals with default storage) */
typedef struct {
  real32_T u;                          /* '<Root>/u' */
} ExtY_pivot_adrc_T;

/* Real-time Model Data Structure */
struct tag_RTM_pivot_adrc_T {
  const char_T * volatile errorStatus;
};

/* Block states (default storage) */
extern DW_pivot_adrc_T pivot_adrc_DW;

/* External inputs (root inport signals with default storage) */
extern ExtU_pivot_adrc_T pivot_adrc_U;

/* External outputs (root outports fed by signals with default storage) */
extern ExtY_pivot_adrc_T pivot_adrc_Y;

/* Model entry point functions */
extern void pivot_adrc_initialize(void);
extern void pivot_adrc_step(void);

/* Real-time Model object */
extern RT_MODEL_pivot_adrc_T *const pivot_adrc_M;

/*-
 * These blocks were eliminated from the model due to optimizations:
 *
 * Block '<S2>/Data Type Duplicate' : Unused code path elimination
 * Block '<S2>/Data Type Propagation' : Unused code path elimination
 */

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
 * '<Root>' : 'pivot_adrc'
 * '<S1>'   : 'pivot_adrc/ESO'
 * '<S2>'   : 'pivot_adrc/Sat'
 */
#endif                                 /* pivot_adrc_h_ */

/*
 * File trailer for generated code.
 *
 * [EOF]
 */
