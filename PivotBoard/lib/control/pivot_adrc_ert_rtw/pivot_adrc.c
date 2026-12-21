/*
 * Academic License - for use in teaching, academic research, and meeting
 * course requirements at degree granting institutions only.  Not for
 * government, commercial, or other organizational use.
 *
 * File: pivot_adrc.c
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

#include "pivot_adrc.h"
#include "rtwtypes.h"

/* Block states (default storage) */
DW_pivot_adrc_T pivot_adrc_DW;

/* External inputs (root inport signals with default storage) */
ExtU_pivot_adrc_T pivot_adrc_U;

/* External outputs (root outports fed by signals with default storage) */
ExtY_pivot_adrc_T pivot_adrc_Y;

/* Real-time model */
static RT_MODEL_pivot_adrc_T pivot_adrc_M_;
RT_MODEL_pivot_adrc_T *const pivot_adrc_M = &pivot_adrc_M_;

/* Model step function */
void pivot_adrc_step(void)
{
  real32_T e;

  /* Product: '<Root>/div_b0' incorporates:
   *  Inport: '<Root>/Kp'
   *  Inport: '<Root>/b0'
   *  Inport: '<Root>/r'
   *  MATLAB Function: '<Root>/ESO'
   *  Product: '<Root>/Kp_mul'
   *  Sum: '<Root>/Sum_e'
   *  Sum: '<Root>/Sum_u'
   */
  pivot_adrc_Y.u = ((pivot_adrc_U.r - pivot_adrc_DW.x1) * pivot_adrc_U.Kp -
                    pivot_adrc_DW.x2) / pivot_adrc_U.b0;

  /* Switch: '<S2>/Switch2' incorporates:
   *  Inport: '<Root>/Umax'
   *  RelationalOperator: '<S2>/LowerRelop1'
   *  RelationalOperator: '<S2>/UpperRelop'
   *  Switch: '<S2>/Switch'
   *  UnaryMinus: '<Root>/neg_Umax'
   */
  if (pivot_adrc_Y.u > pivot_adrc_U.Umax) {
    /* Product: '<Root>/div_b0' incorporates:
     *  Outport: '<Root>/u'
     */
    pivot_adrc_Y.u = pivot_adrc_U.Umax;
  } else if (pivot_adrc_Y.u < -pivot_adrc_U.Umax) {
    /* Product: '<Root>/div_b0' incorporates:
     *  Outport: '<Root>/u'
     *  Switch: '<S2>/Switch'
     *  UnaryMinus: '<Root>/neg_Umax'
     */
    pivot_adrc_Y.u = -pivot_adrc_U.Umax;
  }

  /* End of Switch: '<S2>/Switch2' */

  /* Update for MATLAB Function: '<Root>/ESO' incorporates:
   *  Inport: '<Root>/Ts'
   *  Inport: '<Root>/b0'
   *  Inport: '<Root>/lambda1'
   *  Inport: '<Root>/lambda2'
   *  Inport: '<Root>/y'
   *  Outport: '<Root>/u'
   */
  e = pivot_adrc_U.y - pivot_adrc_DW.x1;
  pivot_adrc_DW.x1 += ((pivot_adrc_U.b0 * pivot_adrc_Y.u + pivot_adrc_DW.x2) +
                       pivot_adrc_U.lambda1 * e) * pivot_adrc_U.Ts;
  pivot_adrc_DW.x2 += pivot_adrc_U.Ts * pivot_adrc_U.lambda2 * e;
}

/* Model initialize function */
void pivot_adrc_initialize(void)
{
  /* (no initialization code required) */
}

/*
 * File trailer for generated code.
 *
 * [EOF]
 */
