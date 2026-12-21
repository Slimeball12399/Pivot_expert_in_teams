/*
 * Academic License - for use in teaching, academic research, and meeting
 * course requirements at degree granting institutions only.  Not for
 * government, commercial, or other organizational use.
 *
 * File: pivot_ahrs.c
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

#include "pivot_ahrs.h"
#include "rtwtypes.h"
#include <math.h>
#include <string.h>
#include "math.h"

/* Block states (default storage) */
DW_pivot_ahrs_T pivot_ahrs_DW;

/* External inputs (root inport signals with default storage) */
ExtU_pivot_ahrs_T pivot_ahrs_U;

/* External outputs (root outports fed by signals with default storage) */
ExtY_pivot_ahrs_T pivot_ahrs_Y;

/* Real-time model */
static RT_MODEL_pivot_ahrs_T pivot_ahrs_M_;
RT_MODEL_pivot_ahrs_T *const pivot_ahrs_M = &pivot_ahrs_M_;
extern real32_T rt_atan2f_snf(real32_T u0, real32_T u1);

/* Forward declaration for local functions */
static void pivot_ahrs_NED_ecompass(const real32_T a[3], const real32_T m[3],
  real32_T R[9]);
static void pivot_ahr_quaternion_quaternion(const real32_T varargin_1[3],
  real32_T *obj_a, real32_T *obj_b, real32_T *obj_c, real32_T *obj_d);
static void QuaternionSimCodegenBase_rotmat(real32_T q_a, real32_T q_b, real32_T
  q_c, real32_T q_d, real32_T r[9]);
static void pivot_ahrs_mrdiv_c(real32_T A[72], const real32_T B[36]);
static void pivot_a_AHRSFilterBase_stepImpl(ahrsfilter_pivot_ahrs_T *obj, const
  real32_T accelIn[3], const real32_T gyroIn[3], const real32_T magIn[3],
  real32_T *orientOut_a, real32_T *orientOut_b, real32_T *orientOut_c, real32_T *
  orientOut_d, real32_T av[3]);
static real_T rtGetInf(void);
static real32_T rtGetInfF(void);
static real_T rtGetMinusInf(void);
static real32_T rtGetMinusInfF(void);
static real_T rtGetNaN(void);
static real32_T rtGetNaNF(void);

/*===========*
 * Constants *
 *===========*/
#define RT_PI                          3.14159265358979323846
#define RT_PIF                         3.1415927F
#define RT_LN_10                       2.30258509299404568402
#define RT_LN_10F                      2.3025851F
#define RT_LOG10E                      0.43429448190325182765
#define RT_LOG10EF                     0.43429449F
#define RT_E                           2.7182818284590452354
#define RT_EF                          2.7182817F

/*
 * UNUSED_PARAMETER(x)
 *   Used to specify that a function parameter (argument) is required but not
 *   accessed by the function body.
 */
#ifndef UNUSED_PARAMETER
#if defined(__LCC__)
#define UNUSED_PARAMETER(x)                                      /* do nothing */
#else

/*
 * This is the semi-ANSI standard way of indicating that an
 * unused function parameter is required.
 */
#define UNUSED_PARAMETER(x)            (void) (x)
#endif
#endif

extern real_T rtInf;
extern real_T rtMinusInf;
extern real_T rtNaN;
extern real32_T rtInfF;
extern real32_T rtMinusInfF;
extern real32_T rtNaNF;
static boolean_T rtIsInf(real_T value);
static boolean_T rtIsInfF(real32_T value);
static boolean_T rtIsNaN(real_T value);
static boolean_T rtIsNaNF(real32_T value);
real_T rtNaN = -(real_T)NAN;
real_T rtInf = (real_T)INFINITY;
real_T rtMinusInf = -(real_T)INFINITY;
real32_T rtNaNF = -(real32_T)NAN;
real32_T rtInfF = (real32_T)INFINITY;
real32_T rtMinusInfF = -(real32_T)INFINITY;

/* Return rtInf needed by the generated code. */
static real_T rtGetInf(void)
{
  return rtInf;
}

/* Get rtInfF needed by the generated code. */
static real32_T rtGetInfF(void)
{
  return rtInfF;
}

/* Return rtMinusInf needed by the generated code. */
static real_T rtGetMinusInf(void)
{
  return rtMinusInf;
}

/* Return rtMinusInfF needed by the generated code. */
static real32_T rtGetMinusInfF(void)
{
  return rtMinusInfF;
}

/* Return rtNaN needed by the generated code. */
static real_T rtGetNaN(void)
{
  return rtNaN;
}

/* Return rtNaNF needed by the generated code. */
static real32_T rtGetNaNF(void)
{
  return rtNaNF;
}

/* Test if value is infinite */
static boolean_T rtIsInf(real_T value)
{
  return (boolean_T)isinf(value);
}

/* Test if single-precision value is infinite */
static boolean_T rtIsInfF(real32_T value)
{
  return (boolean_T)isinf(value);
}

/* Test if value is not a number */
static boolean_T rtIsNaN(real_T value)
{
  return (boolean_T)(isnan(value) != 0);
}

/* Test if single-precision value is not a number */
static boolean_T rtIsNaNF(real32_T value)
{
  return (boolean_T)(isnan(value) != 0);
}

/* Function for MATLAB Function: '<Root>/AHRS_euler' */
static void pivot_ahrs_NED_ecompass(const real32_T a[3], const real32_T m[3],
  real32_T R[9])
{
  int32_T i2;
  int32_T xpageoffset;
  real32_T c_x[9];
  real32_T Reast[3];
  real32_T R_0;
  boolean_T x[9];
  boolean_T b_x[3];
  boolean_T exitg1;
  boolean_T nanPageIdx;
  Reast[0] = a[1] * m[2] - m[1] * a[2];
  Reast[1] = m[0] * a[2] - a[0] * m[2];
  Reast[2] = a[0] * m[1] - m[0] * a[1];
  R[6] = a[0];
  R[3] = Reast[0];
  R[7] = a[1];
  R[4] = Reast[1];
  R[8] = a[2];
  R[5] = Reast[2];
  R[0] = Reast[1] * a[2] - a[1] * Reast[2];
  R[1] = a[0] * Reast[2] - Reast[0] * a[2];
  R[2] = Reast[0] * a[1] - a[0] * Reast[1];
  for (i2 = 0; i2 < 9; i2++) {
    R_0 = R[i2];
    c_x[i2] = R_0 * R_0;
  }

  for (i2 = 0; i2 < 3; i2++) {
    xpageoffset = i2 * 3;
    Reast[i2] = sqrtf((c_x[xpageoffset + 1] + c_x[xpageoffset]) +
                      c_x[xpageoffset + 2]);
  }

  for (i2 = 0; i2 < 9; i2++) {
    c_x[i2] = R[i2];
  }

  for (i2 = 0; i2 < 3; i2++) {
    R_0 = Reast[i2];
    R[3 * i2] = c_x[3 * i2] / R_0;
    xpageoffset = 3 * i2 + 1;
    R[xpageoffset] = c_x[xpageoffset] / R_0;
    xpageoffset = 3 * i2 + 2;
    R[xpageoffset] = c_x[xpageoffset] / R_0;
  }

  for (i2 = 0; i2 < 9; i2++) {
    x[i2] = rtIsNaNF(R[i2]);
  }

  b_x[0] = false;
  b_x[1] = false;
  b_x[2] = false;
  i2 = 0;
  for (xpageoffset = 0; xpageoffset < 3; xpageoffset++) {
    int32_T ix;
    ix = i2 + 1;
    i2 += 3;
    exitg1 = false;
    while (!exitg1 && (ix <= i2)) {
      if (x[ix - 1]) {
        b_x[xpageoffset] = true;
        exitg1 = true;
      } else {
        ix++;
      }
    }
  }

  nanPageIdx = false;
  i2 = 0;
  exitg1 = false;
  while (!exitg1 && (i2 < 3)) {
    if (b_x[i2]) {
      nanPageIdx = true;
      exitg1 = true;
    } else {
      i2++;
    }
  }

  if (nanPageIdx) {
    for (i2 = 0; i2 < 9; i2++) {
      R[i2] = 0.0F;
    }

    R[0] = 1.0F;
    R[4] = 1.0F;
    R[8] = 1.0F;
  }
}

/* Function for MATLAB Function: '<Root>/AHRS_euler' */
static void pivot_ahr_quaternion_quaternion(const real32_T varargin_1[3],
  real32_T *obj_a, real32_T *obj_b, real32_T *obj_c, real32_T *obj_d)
{
  real32_T st;
  real32_T st_tmp;
  real32_T theta;
  *obj_a = 1.0F;
  *obj_b = 0.0F;
  *obj_c = 0.0F;
  *obj_d = 0.0F;
  theta = sqrtf((varargin_1[0] * varargin_1[0] + varargin_1[1] * varargin_1[1])
                + varargin_1[2] * varargin_1[2]);
  st_tmp = theta / 2.0F;
  st = sinf(st_tmp);
  if (theta != 0.0F) {
    *obj_a = cosf(st_tmp);
    *obj_b = varargin_1[0] / theta * st;
    *obj_c = varargin_1[1] / theta * st;
    *obj_d = varargin_1[2] / theta * st;
  }
}

/* Function for MATLAB Function: '<Root>/AHRS_euler' */
static void QuaternionSimCodegenBase_rotmat(real32_T q_a, real32_T q_b, real32_T
  q_c, real32_T q_d, real32_T r[9])
{
  real32_T N;
  real32_T aasq;
  real32_T ab2;
  real32_T ac2;
  real32_T ad2;
  real32_T bc2;
  real32_T bd2;
  real32_T cd2;
  real32_T qb;
  real32_T qc;
  N = sqrtf(((q_a * q_a + q_b * q_b) + q_c * q_c) + q_d * q_d);
  aasq = q_a / N;
  qb = q_b / N;
  qc = q_c / N;
  N = q_d / N;
  ab2 = aasq * qb * 2.0F;
  ac2 = aasq * qc * 2.0F;
  ad2 = aasq * N * 2.0F;
  bc2 = qb * qc * 2.0F;
  bd2 = qb * N * 2.0F;
  cd2 = qc * N * 2.0F;
  aasq = aasq * aasq * 2.0F - 1.0F;
  r[0] = qb * qb * 2.0F + aasq;
  r[3] = bc2 + ad2;
  r[6] = bd2 - ac2;
  r[1] = bc2 - ad2;
  r[4] = qc * qc * 2.0F + aasq;
  r[7] = cd2 + ab2;
  r[2] = bd2 + ac2;
  r[5] = cd2 - ab2;
  r[8] = N * N * 2.0F + aasq;
}

/* Function for MATLAB Function: '<Root>/AHRS_euler' */
static void pivot_ahrs_mrdiv_c(real32_T A[72], const real32_T B[36])
{
  int32_T b_jBcol;
  int32_T d_j;
  int32_T jA;
  int32_T jBcol;
  int32_T jj;
  int32_T kBcol;
  int32_T n;
  real32_T b_A[36];
  real32_T smax;
  int8_T ipiv[6];
  memcpy(&b_A[0], &B[0], 36U * sizeof(real32_T));
  for (d_j = 0; d_j < 6; d_j++) {
    ipiv[d_j] = (int8_T)(d_j + 1);
  }

  for (d_j = 0; d_j < 5; d_j++) {
    jj = d_j * 7;
    n = 7 - d_j;
    b_jBcol = 0;
    smax = fabsf(b_A[jj]);
    for (jBcol = 2; jBcol < n; jBcol++) {
      real32_T s;
      s = fabsf(b_A[(jj + jBcol) - 1]);
      if (s > smax) {
        b_jBcol = jBcol - 1;
        smax = s;
      }
    }

    if (b_A[jj + b_jBcol] != 0.0F) {
      if (b_jBcol != 0) {
        n = d_j + b_jBcol;
        ipiv[d_j] = (int8_T)(n + 1);
        for (jBcol = 0; jBcol < 6; jBcol++) {
          b_jBcol = jBcol * 6 + d_j;
          smax = b_A[b_jBcol];
          jA = jBcol * 6 + n;
          b_A[b_jBcol] = b_A[jA];
          b_A[jA] = smax;
        }
      }

      n = (jj - d_j) + 6;
      for (jBcol = jj + 2; jBcol <= n; jBcol++) {
        b_A[jBcol - 1] /= b_A[jj];
      }
    }

    b_jBcol = 4 - d_j;
    jA = jj + 8;
    for (jBcol = 0; jBcol <= b_jBcol; jBcol++) {
      smax = b_A[(jBcol * 6 + jj) + 6];
      if (smax != 0.0F) {
        kBcol = (jA - d_j) + 4;
        for (n = jA; n <= kBcol; n++) {
          b_A[n - 1] += b_A[((jj + n) - jA) + 1] * -smax;
        }
      }

      jA += 6;
    }
  }

  for (jj = 0; jj < 6; jj++) {
    jBcol = 12 * jj;
    jA = 6 * jj;
    for (n = 0; n < jj; n++) {
      kBcol = 12 * n;
      smax = b_A[n + jA];
      if (smax != 0.0F) {
        for (b_jBcol = 0; b_jBcol < 12; b_jBcol++) {
          d_j = b_jBcol + jBcol;
          A[d_j] -= A[b_jBcol + kBcol] * smax;
        }
      }
    }

    smax = 1.0F / b_A[jj + jA];
    for (n = 0; n < 12; n++) {
      d_j = n + jBcol;
      A[d_j] *= smax;
    }
  }

  for (jj = 5; jj >= 0; jj--) {
    b_jBcol = 12 * jj;
    jA = 6 * jj - 1;
    for (jBcol = jj + 2; jBcol < 7; jBcol++) {
      kBcol = (jBcol - 1) * 12;
      smax = b_A[jBcol + jA];
      if (smax != 0.0F) {
        for (n = 0; n < 12; n++) {
          d_j = n + b_jBcol;
          A[d_j] -= A[n + kBcol] * smax;
        }
      }
    }
  }

  for (jj = 4; jj >= 0; jj--) {
    int8_T ipiv_0;
    ipiv_0 = ipiv[jj];
    if (jj + 1 != ipiv_0) {
      for (jBcol = 0; jBcol < 12; jBcol++) {
        n = 12 * jj + jBcol;
        smax = A[n];
        d_j = (ipiv_0 - 1) * 12 + jBcol;
        A[n] = A[d_j];
        A[d_j] = smax;
      }
    }
  }
}

real32_T rt_atan2f_snf(real32_T u0, real32_T u1)
{
  real32_T y;
  if (rtIsNaNF(u0) || rtIsNaNF(u1)) {
    y = (rtNaNF);
  } else if (rtIsInfF(u0) && rtIsInfF(u1)) {
    int32_T tmp;
    int32_T tmp_0;
    if (u0 > 0.0F) {
      tmp = 1;
    } else {
      tmp = -1;
    }

    if (u1 > 0.0F) {
      tmp_0 = 1;
    } else {
      tmp_0 = -1;
    }

    y = atan2f((real32_T)tmp, (real32_T)tmp_0);
  } else if (u1 == 0.0F) {
    if (u0 > 0.0F) {
      y = RT_PIF / 2.0F;
    } else if (u0 < 0.0F) {
      y = -(RT_PIF / 2.0F);
    } else {
      y = 0.0F;
    }
  } else {
    y = atan2f(u0, u1);
  }

  return y;
}

/* Function for MATLAB Function: '<Root>/AHRS_euler' */
static void pivot_a_AHRSFilterBase_stepImpl(ahrsfilter_pivot_ahrs_T *obj, const
  real32_T accelIn[3], const real32_T gyroIn[3], const real32_T magIn[3],
  real32_T *orientOut_a, real32_T *orientOut_b, real32_T *orientOut_c, real32_T *
  orientOut_d, real32_T av[3])
{
  real_T e_a;
  real_T f_a;
  int32_T H_tmp;
  int32_T H_tmp_0;
  int32_T f_k;
  int32_T idx;
  int32_T iindx;
  real32_T Ppost[144];
  real32_T H[72];
  real32_T H_0[72];
  real32_T K[72];
  real32_T tmp[36];
  real32_T tmp_0[36];
  real32_T xe_post[12];
  real32_T Rprior[9];
  real32_T h1[9];
  real32_T h1_0[9];
  real32_T h2[9];
  real32_T res[6];
  real32_T b_x[4];
  real32_T gravityAccelGyroDiff[3];
  real32_T mtmp[3];
  real32_T absxk;
  real32_T b_a;
  real32_T invpa;
  real32_T invpd;
  real32_T pa;
  real32_T pd;
  real32_T q_b;
  real32_T q_c;
  real32_T qerr_a;
  real32_T qerr_b;
  real32_T qerr_c;
  real32_T qerr_d;
  real32_T scale;
  real32_T t;
  real32_T xb;
  real32_T xc;
  real32_T xd;
  real32_T y;
  real32_T y_0;
  real32_T y_1;
  boolean_T isJamming;
  static const int8_T i[9] = { 1, 0, 0, 0, 1, 0, 0, 0, 1 };

  static const int8_T j[9] = { -1, 0, 0, 0, -1, 0, 0, 0, -1 };

  int32_T exitg2;
  boolean_T exitg1;
  pd = obj->pOrientPost.a;
  pa = obj->pOrientPost.b;
  invpd = obj->pOrientPost.c;
  invpa = obj->pOrientPost.d;
  av[0] = gyroIn[0] - obj->pGyroOffset[0];
  av[1] = gyroIn[1] - obj->pGyroOffset[1];
  av[2] = gyroIn[2] - obj->pGyroOffset[2];
  if (obj->pFirstTime) {
    pivot_ahrs_NED_ecompass(accelIn, magIn, Rprior);
    pd = (Rprior[0] + Rprior[4]) + Rprior[8];
    b_x[0] = (pd * 2.0F + 1.0F) - pd;
    b_x[1] = (2.0F * Rprior[0] + 1.0F) - pd;
    b_x[2] = (2.0F * Rprior[4] + 1.0F) - pd;
    b_x[3] = (2.0F * Rprior[8] + 1.0F) - pd;
    if (!rtIsNaNF(b_x[0])) {
      idx = 1;
    } else {
      idx = 0;
      f_k = 2;
      exitg1 = false;
      while (!exitg1 && (f_k < 5)) {
        if (!rtIsNaNF(b_x[f_k - 1])) {
          idx = f_k;
          exitg1 = true;
        } else {
          f_k++;
        }
      }
    }

    if (idx == 0) {
      pd = b_x[0];
      iindx = 1;
    } else {
      pd = b_x[idx - 1];
      iindx = idx;
      for (f_k = idx + 1; f_k < 5; f_k++) {
        pa = b_x[f_k - 1];
        if (pd < pa) {
          pd = pa;
          iindx = f_k;
        }
      }
    }

    switch (iindx) {
     case 1:
      pa = sqrtf(pd);
      pd = 0.5F * pa;
      invpa = 0.5F / pa;
      pa = (Rprior[7] - Rprior[5]) * invpa;
      invpd = (Rprior[2] - Rprior[6]) * invpa;
      invpa *= Rprior[3] - Rprior[1];
      break;

     case 2:
      pd = sqrtf(pd);
      pa = 0.5F * pd;
      invpa = 0.5F / pd;
      pd = (Rprior[7] - Rprior[5]) * invpa;
      invpd = (Rprior[1] + Rprior[3]) * invpa;
      invpa *= Rprior[2] + Rprior[6];
      break;

     case 3:
      pd = sqrtf(pd);
      invpd = 0.5F * pd;
      invpa = 0.5F / pd;
      pd = (Rprior[2] - Rprior[6]) * invpa;
      pa = (Rprior[1] + Rprior[3]) * invpa;
      invpa *= Rprior[5] + Rprior[7];
      break;

     default:
      pd = sqrtf(pd);
      invpa = 0.5F * pd;
      invpd = 0.5F / pd;
      pd = (Rprior[3] - Rprior[1]) * invpd;
      pa = (Rprior[2] + Rprior[6]) * invpd;
      invpd *= Rprior[5] + Rprior[7];
      break;
    }

    if (pd < 0.0F) {
      pd = -pd;
      pa = -pa;
      invpd = -invpd;
      invpa = -invpa;
    }
  }

  gravityAccelGyroDiff[0] = (gyroIn[0] - obj->pGyroOffset[0]) *
    obj->pSensorPeriod;
  gravityAccelGyroDiff[1] = (gyroIn[1] - obj->pGyroOffset[1]) *
    obj->pSensorPeriod;
  gravityAccelGyroDiff[2] = (gyroIn[2] - obj->pGyroOffset[2]) *
    obj->pSensorPeriod;
  pivot_ahr_quaternion_quaternion(gravityAccelGyroDiff, &qerr_a, &qerr_b,
    &qerr_c, &qerr_d);
  xb = pa;
  xc = invpd;
  xd = invpa;
  invpa = ((pd * qerr_d + pa * qerr_c) - invpd * qerr_b) + invpa * qerr_a;
  invpd = ((pd * qerr_c - pa * qerr_d) + invpd * qerr_a) + xd * qerr_b;
  pa = ((pd * qerr_b + pa * qerr_a) + xc * qerr_d) - xd * qerr_c;
  pd = ((pd * qerr_a - xb * qerr_b) - xc * qerr_c) - xd * qerr_d;
  if (pd < 0.0F) {
    pd = -pd;
    pa = -pa;
    invpd = -invpd;
    invpa = -invpa;
  }

  QuaternionSimCodegenBase_rotmat(pd, pa, invpd, invpa, Rprior);
  scale = Rprior[6] * 9.81F;
  mtmp[0] = scale;
  xb = (real32_T)obj->LinearAccelerationDecayFactor * obj->pLinAccelPost[0];
  xc = xb;
  gravityAccelGyroDiff[0] = (accelIn[0] + xb) - scale;
  scale = Rprior[7] * 9.81F;
  mtmp[1] = scale;
  xb = (real32_T)obj->LinearAccelerationDecayFactor * obj->pLinAccelPost[1];
  xd = xb;
  gravityAccelGyroDiff[1] = (accelIn[1] + xb) - scale;
  scale = Rprior[8] * 9.81F;
  xb = (real32_T)obj->LinearAccelerationDecayFactor * obj->pLinAccelPost[2];
  gravityAccelGyroDiff[2] = (accelIn[2] + xb) - scale;
  y = 0.0F;
  y_0 = 0.0F;
  y_1 = 0.0F;
  for (idx = 0; idx < 3; idx++) {
    qerr_a = obj->pMagVec[idx];
    y += Rprior[3 * idx] * qerr_a;
    y_0 += Rprior[3 * idx + 1] * qerr_a;
    y_1 += Rprior[3 * idx + 2] * qerr_a;
  }

  for (idx = 0; idx < 9; idx++) {
    h1[idx] = 0.0F;
  }

  h1[3] = scale;
  h1[6] = -mtmp[1];
  h1[7] = mtmp[0];
  for (idx = 0; idx < 3; idx++) {
    h1_0[3 * idx] = h1[3 * idx];
    f_k = 3 * idx + 1;
    h1_0[f_k] = h1[f_k] - h1[idx + 3];
    f_k = 3 * idx + 2;
    h1_0[f_k] = h1[f_k] - h1[idx + 6];
  }

  for (idx = 0; idx < 9; idx++) {
    h1[idx] = h1_0[idx];
    h2[idx] = 0.0F;
  }

  h2[3] = y_1;
  h2[6] = -y_0;
  h2[7] = y;
  for (idx = 0; idx < 3; idx++) {
    h1_0[3 * idx] = h2[3 * idx];
    f_k = 3 * idx + 1;
    h1_0[f_k] = h2[f_k] - h2[idx + 3];
    f_k = 3 * idx + 2;
    h1_0[f_k] = h2[f_k] - h2[idx + 6];
  }

  for (idx = 0; idx < 9; idx++) {
    h2[idx] = h1_0[idx];
  }

  for (idx = 0; idx < 3; idx++) {
    y = h1[3 * idx];
    H[6 * idx] = y;
    iindx = (idx + 3) * 6;
    H[iindx] = -y * obj->pKalmanPeriod;
    H_tmp = (idx + 6) * 6;
    H[H_tmp] = i[3 * idx];
    H_tmp_0 = (idx + 9) * 6;
    H[H_tmp_0] = 0.0F;
    y = h2[3 * idx];
    H[6 * idx + 3] = y;
    H[iindx + 3] = -y * obj->pKalmanPeriod;
    H[H_tmp + 3] = 0.0F;
    H[H_tmp_0 + 3] = j[3 * idx];
    f_k = 3 * idx + 1;
    y = h1[f_k];
    H[6 * idx + 1] = y;
    H[iindx + 1] = -y * obj->pKalmanPeriod;
    H[H_tmp + 1] = i[f_k];
    H[H_tmp_0 + 1] = 0.0F;
    y = h2[f_k];
    H[6 * idx + 4] = y;
    H[iindx + 4] = -y * obj->pKalmanPeriod;
    H[H_tmp + 4] = 0.0F;
    H[H_tmp_0 + 4] = j[f_k];
    f_k = 3 * idx + 2;
    y = h1[f_k];
    H[6 * idx + 2] = y;
    H[iindx + 2] = -y * obj->pKalmanPeriod;
    H[H_tmp + 2] = i[f_k];
    H[H_tmp_0 + 2] = 0.0F;
    y = h2[f_k];
    H[6 * idx + 5] = y;
    H[iindx + 5] = -y * obj->pKalmanPeriod;
    H[H_tmp + 5] = 0.0F;
    H[H_tmp_0 + 5] = j[f_k];
  }

  for (idx = 0; idx < 6; idx++) {
    for (f_k = 0; f_k < 12; f_k++) {
      K[f_k + 12 * idx] = H[6 * f_k + idx];
    }
  }

  for (idx = 0; idx < 12; idx++) {
    for (f_k = 0; f_k < 6; f_k++) {
      H_0[f_k + 6 * idx] = 0.0F;
    }

    for (f_k = 0; f_k < 12; f_k++) {
      qerr_a = obj->pQw[12 * idx + f_k];
      for (H_tmp = 0; H_tmp < 6; H_tmp++) {
        iindx = 6 * idx + H_tmp;
        H_0[iindx] += H[6 * f_k + H_tmp] * qerr_a;
      }
    }
  }

  for (idx = 0; idx < 6; idx++) {
    for (f_k = 0; f_k < 6; f_k++) {
      tmp_0[f_k + 6 * idx] = 0.0F;
    }

    for (f_k = 0; f_k < 12; f_k++) {
      qerr_a = K[12 * idx + f_k];
      for (H_tmp = 0; H_tmp < 6; H_tmp++) {
        iindx = 6 * idx + H_tmp;
        tmp_0[iindx] += H_0[6 * f_k + H_tmp] * qerr_a;
      }
    }
  }

  for (idx = 0; idx < 6; idx++) {
    for (f_k = 0; f_k < 6; f_k++) {
      H_tmp = 6 * f_k + idx;
      tmp[f_k + 6 * idx] = tmp_0[H_tmp] + obj->pQv[H_tmp];
    }

    for (f_k = 0; f_k < 12; f_k++) {
      H_0[f_k + 12 * idx] = 0.0F;
    }

    for (f_k = 0; f_k < 12; f_k++) {
      qerr_a = K[12 * idx + f_k];
      for (H_tmp = 0; H_tmp < 12; H_tmp++) {
        iindx = 12 * idx + H_tmp;
        H_0[iindx] += obj->pQw[12 * f_k + H_tmp] * qerr_a;
      }
    }
  }

  memcpy(&K[0], &H_0[0], 72U * sizeof(real32_T));
  pivot_ahrs_mrdiv_c(K, tmp);
  y = obj->pMagVec[1];
  y_0 = obj->pMagVec[0];
  y_1 = obj->pMagVec[2];
  for (idx = 0; idx < 3; idx++) {
    res[idx] = gravityAccelGyroDiff[idx];
    res[idx + 3] = magIn[idx] - ((Rprior[idx + 3] * y + Rprior[idx] * y_0) +
      Rprior[idx + 6] * y_1);
  }

  y = 0.0F;
  y_0 = 0.0F;
  y_1 = 0.0F;
  for (idx = 0; idx < 6; idx++) {
    qerr_a = res[idx];
    y += K[12 * idx + 9] * qerr_a;
    y_0 += K[12 * idx + 10] * qerr_a;
    y_1 += K[12 * idx + 11] * qerr_a;
  }

  mtmp[2] = y_1;
  mtmp[1] = y_0;
  mtmp[0] = y;
  scale = 1.2924697E-26F;
  absxk = fabsf(y);
  if (absxk > 1.2924697E-26F) {
    b_a = 1.0F;
    scale = absxk;
  } else {
    t = absxk / 1.2924697E-26F;
    b_a = t * t;
  }

  absxk = fabsf(y_0);
  if (absxk > scale) {
    t = scale / absxk;
    b_a = b_a * t * t + 1.0F;
    scale = absxk;
  } else {
    t = absxk / scale;
    b_a += t * t;
  }

  absxk = fabsf(y_1);
  if (absxk > scale) {
    t = scale / absxk;
    b_a = b_a * t * t + 1.0F;
    scale = absxk;
  } else {
    t = absxk / scale;
    b_a += t * t;
  }

  b_a = scale * sqrtf(b_a);
  if (rtIsNaNF(b_a)) {
    idx = 0;
    do {
      exitg2 = 0;
      if (idx < 3) {
        if (rtIsNaNF(mtmp[idx])) {
          exitg2 = 1;
        } else {
          idx++;
        }
      } else {
        b_a = (rtInfF);
        exitg2 = 1;
      }
    } while (exitg2 == 0);
  }

  isJamming = (b_a * b_a > obj->ExpectedMagneticFieldStrength *
               obj->ExpectedMagneticFieldStrength * 4.0);
  if (isJamming) {
    for (idx = 0; idx < 9; idx++) {
      Rprior[idx] = 0.0F;
    }

    for (idx = 0; idx < 3; idx++) {
      qerr_a = gravityAccelGyroDiff[idx];
      for (f_k = 0; f_k < 9; f_k++) {
        Rprior[f_k] += K[12 * idx + f_k] * qerr_a;
      }
    }

    mtmp[0] = Rprior[0];
    gravityAccelGyroDiff[0] = Rprior[3];
    scale = Rprior[6];
    mtmp[1] = Rprior[1];
    gravityAccelGyroDiff[1] = Rprior[4];
    absxk = Rprior[7];
    mtmp[2] = Rprior[2];
    gravityAccelGyroDiff[2] = Rprior[5];
    t = Rprior[8];
  } else {
    for (idx = 0; idx < 12; idx++) {
      xe_post[idx] = 0.0F;
    }

    for (idx = 0; idx < 6; idx++) {
      qerr_a = res[idx];
      for (f_k = 0; f_k < 12; f_k++) {
        xe_post[f_k] += K[12 * idx + f_k] * qerr_a;
      }
    }

    mtmp[0] = xe_post[0];
    gravityAccelGyroDiff[0] = xe_post[3];
    scale = xe_post[6];
    mtmp[1] = xe_post[1];
    gravityAccelGyroDiff[1] = xe_post[4];
    absxk = xe_post[7];
    mtmp[2] = xe_post[2];
    gravityAccelGyroDiff[2] = xe_post[5];
    t = xe_post[8];
  }

  pivot_ahr_quaternion_quaternion(mtmp, &qerr_a, &qerr_b, &qerr_c, &qerr_d);
  b_a = ((pd * -qerr_d + pa * -qerr_c) - invpd * -qerr_b) + invpa * qerr_a;
  q_c = ((pd * -qerr_c - pa * -qerr_d) + invpd * qerr_a) + invpa * -qerr_b;
  q_b = ((pd * -qerr_b + pa * qerr_a) + invpd * -qerr_d) - invpa * -qerr_c;
  pd = ((pd * qerr_a - pa * -qerr_b) - invpd * -qerr_c) - invpa * -qerr_d;
  if (pd < 0.0F) {
    pd = -pd;
    q_b = -q_b;
    q_c = -q_c;
    b_a = -b_a;
  }

  pa = sqrtf(((pd * pd + q_b * q_b) + q_c * q_c) + b_a * b_a);
  pd /= pa;
  q_b /= pa;
  q_c /= pa;
  b_a /= pa;
  if (!isJamming) {
    QuaternionSimCodegenBase_rotmat(pd, q_b, q_c, b_a, Rprior);
    for (idx = 0; idx < 3; idx++) {
      mtmp[idx] = obj->pMagVec[idx] - ((Rprior[3 * idx + 1] * y_0 + Rprior[3 *
        idx] * y) + Rprior[3 * idx + 2] * y_1);
    }

    pa = rt_atan2f_snf(mtmp[2], mtmp[0]);
    if (pa < -obj->pInclinationLimit) {
      pa = -1.5707964F;
    }

    if (pa > obj->pInclinationLimit) {
      pa = 1.5707964F;
    }

    obj->pMagVec[0] = 0.0F;
    obj->pMagVec[1] = 0.0F;
    obj->pMagVec[2] = 0.0F;
    obj->pMagVec[0] = cosf(pa);
    obj->pMagVec[2] = sinf(pa);
    obj->pMagVec[0] *= (real32_T)obj->ExpectedMagneticFieldStrength;
    obj->pMagVec[1] *= (real32_T)obj->ExpectedMagneticFieldStrength;
    obj->pMagVec[2] *= (real32_T)obj->ExpectedMagneticFieldStrength;
  }

  for (idx = 0; idx < 12; idx++) {
    for (f_k = 0; f_k < 6; f_k++) {
      H_0[f_k + 6 * idx] = 0.0F;
    }

    for (f_k = 0; f_k < 12; f_k++) {
      qerr_a = obj->pQw[12 * idx + f_k];
      for (H_tmp = 0; H_tmp < 6; H_tmp++) {
        iindx = 6 * idx + H_tmp;
        H_0[iindx] += H[6 * f_k + H_tmp] * qerr_a;
      }
    }
  }

  for (idx = 0; idx < 12; idx++) {
    for (f_k = 0; f_k < 12; f_k++) {
      qerr_a = 0.0F;
      for (H_tmp = 0; H_tmp < 6; H_tmp++) {
        qerr_a += K[12 * H_tmp + idx] * H_0[6 * f_k + H_tmp];
      }

      iindx = 12 * f_k + idx;
      Ppost[iindx] = obj->pQw[iindx] - qerr_a;
    }
  }

  memset(&obj->pQw[0], 0, 144U * sizeof(real32_T));
  pa = obj->pKalmanPeriod * obj->pKalmanPeriod;
  invpd = (real32_T)(obj->GyroscopeDriftNoise + obj->GyroscopeNoise);
  obj->pQw[0] = (Ppost[39] + invpd) * pa + Ppost[0];
  obj->pQw[39] = Ppost[39] + (real32_T)obj->GyroscopeDriftNoise;
  obj->pQw[13] = (Ppost[52] + invpd) * pa + Ppost[13];
  obj->pQw[52] = Ppost[52] + (real32_T)obj->GyroscopeDriftNoise;
  obj->pQw[26] = (Ppost[65] + invpd) * pa + Ppost[26];
  obj->pQw[65] = Ppost[65] + (real32_T)obj->GyroscopeDriftNoise;
  mtmp[0] = -obj->pKalmanPeriod * obj->pQw[39];
  mtmp[1] = -obj->pKalmanPeriod * obj->pQw[52];
  mtmp[2] = -obj->pKalmanPeriod * obj->pQw[65];
  e_a = obj->LinearAccelerationDecayFactor * obj->LinearAccelerationDecayFactor;
  f_a = obj->MagneticDisturbanceDecayFactor *
    obj->MagneticDisturbanceDecayFactor;
  obj->pFirstTime = false;
  obj->pOrientPost.a = pd;
  obj->pOrientPost.b = q_b;
  obj->pOrientPost.c = q_c;
  obj->pOrientPost.d = b_a;
  obj->pQw[3] = mtmp[0];
  obj->pQw[36] = mtmp[0];
  obj->pQw[78] = (real32_T)e_a * Ppost[78] + (real32_T)
    obj->LinearAccelerationNoise;
  obj->pQw[117] = (real32_T)f_a * Ppost[117] + (real32_T)
    obj->MagneticDisturbanceNoise;
  obj->pGyroOffset[0] -= gravityAccelGyroDiff[0];
  obj->pLinAccelPost[0] = xc - scale;
  obj->pQw[16] = mtmp[1];
  obj->pQw[49] = mtmp[1];
  obj->pQw[91] = (real32_T)e_a * Ppost[91] + (real32_T)
    obj->LinearAccelerationNoise;
  obj->pQw[130] = (real32_T)f_a * Ppost[130] + (real32_T)
    obj->MagneticDisturbanceNoise;
  obj->pGyroOffset[1] -= gravityAccelGyroDiff[1];
  obj->pLinAccelPost[1] = xd - absxk;
  obj->pQw[29] = mtmp[2];
  obj->pQw[62] = mtmp[2];
  obj->pQw[104] = (real32_T)e_a * Ppost[104] + (real32_T)
    obj->LinearAccelerationNoise;
  obj->pQw[143] = (real32_T)f_a * Ppost[143] + (real32_T)
    obj->MagneticDisturbanceNoise;
  obj->pGyroOffset[2] -= gravityAccelGyroDiff[2];
  obj->pLinAccelPost[2] = xb - t;
  *orientOut_a = obj->pOrientPost.a;
  *orientOut_b = obj->pOrientPost.b;
  *orientOut_c = obj->pOrientPost.c;
  *orientOut_d = obj->pOrientPost.d;
}

/* Model step function */
void pivot_ahrs_step(void)
{
  int32_T i;
  int32_T tmp;
  int32_T tmp_0;
  real32_T c_a;
  real32_T c_a_tmp;
  real32_T euler_tmp;
  real32_T euler_tmp_0;
  real32_T euler_tmp_1;
  real32_T euler_tmp_2;
  real32_T q_c;
  real32_T q_d;
  int8_T b[9];
  static const int8_T d[9] = { 1, 0, 0, 0, 1, 0, 0, 0, 1 };

  static const real32_T e[144] = { 6.0923485E-6F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F,
    0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 6.0923485E-6F, 0.0F, 0.0F, 0.0F,
    0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 6.0923485E-6F, 0.0F,
    0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F,
    7.6154356E-5F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F,
    0.0F, 0.0F, 7.6154356E-5F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F,
    0.0F, 0.0F, 0.0F, 0.0F, 7.6154356E-5F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F,
    0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.00962361F, 0.0F, 0.0F, 0.0F, 0.0F,
    0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.00962361F, 0.0F, 0.0F,
    0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.00962361F,
    0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.6F,
    0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.6F,
    0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0.6F
  };

  /* MATLAB Function: '<Root>/AHRS_euler' incorporates:
   *  Inport: '<Root>/accel'
   *  Inport: '<Root>/gyro'
   *  Inport: '<Root>/mag'
   *  Outport: '<Root>/angvel'
   */
  if (!pivot_ahrs_DW.F_not_empty) {
    pivot_ahrs_DW.F.MagnetometerNoise = 0.1;
    pivot_ahrs_DW.F.MagneticDisturbanceNoise = 0.5;
    pivot_ahrs_DW.F.MagneticDisturbanceDecayFactor = 0.5;
    pivot_ahrs_DW.F.ExpectedMagneticFieldStrength = 50.0;
    pivot_ahrs_DW.F.AccelerometerNoise = 0.0001924722;
    pivot_ahrs_DW.F.GyroscopeNoise = 9.1385E-5;
    pivot_ahrs_DW.F.GyroscopeDriftNoise = 3.0462E-13;
    pivot_ahrs_DW.F.LinearAccelerationNoise = 0.009623610000000001;
    pivot_ahrs_DW.F.LinearAccelerationDecayFactor = 0.5;
    pivot_ahrs_DW.F.isInitialized = 0;
    pivot_ahrs_DW.F_not_empty = true;
  }

  if (pivot_ahrs_DW.F.isInitialized != 1) {
    pivot_ahrs_DW.F.isInitialized = 1;
    pivot_ahrs_DW.F.pSensorPeriod = 0.005F;
    pivot_ahrs_DW.F.pKalmanPeriod = 0.005F;
    pivot_ahrs_DW.F.TunablePropsChanged = false;
    pivot_ahrs_DW.F.pOrientPost.a = 1.0F;
    pivot_ahrs_DW.F.pOrientPost.b = 0.0F;
    pivot_ahrs_DW.F.pOrientPost.c = 0.0F;
    pivot_ahrs_DW.F.pOrientPost.d = 0.0F;
    pivot_ahrs_DW.F.pInputPrototype[0] = pivot_ahrs_U.accel[0];
    pivot_ahrs_DW.F.pGyroOffset[0] = 0.0F;
    pivot_ahrs_DW.F.pInputPrototype[1] = pivot_ahrs_U.accel[1];
    pivot_ahrs_DW.F.pGyroOffset[1] = 0.0F;
    pivot_ahrs_DW.F.pMagVec[1] = 0.0F;
    pivot_ahrs_DW.F.pInputPrototype[2] = pivot_ahrs_U.accel[2];
    pivot_ahrs_DW.F.pGyroOffset[2] = 0.0F;
    pivot_ahrs_DW.F.pMagVec[2] = 0.0F;
    pivot_ahrs_DW.F.pMagVec[0] = (real32_T)
      pivot_ahrs_DW.F.ExpectedMagneticFieldStrength;
    c_a_tmp = (real32_T)(pivot_ahrs_DW.F.GyroscopeDriftNoise +
                         pivot_ahrs_DW.F.GyroscopeNoise) * 2.5E-5F;
    c_a = (real32_T)(pivot_ahrs_DW.F.AccelerometerNoise +
                     pivot_ahrs_DW.F.LinearAccelerationNoise) + c_a_tmp;
    c_a_tmp += (real32_T)(pivot_ahrs_DW.F.MagnetometerNoise +
                          pivot_ahrs_DW.F.MagneticDisturbanceNoise);
    for (i = 0; i < 9; i++) {
      b[i] = 0;
    }

    b[0] = 1;
    b[4] = 1;
    b[8] = 1;
    memset(&pivot_ahrs_DW.F.pQv[0], 0, 36U * sizeof(real32_T));
    for (i = 0; i < 3; i++) {
      pivot_ahrs_DW.F.pQv[6 * i] = (real32_T)b[3 * i] * c_a;
      tmp_0 = (i + 3) * 6;
      pivot_ahrs_DW.F.pQv[tmp_0 + 3] = (real32_T)d[3 * i] * c_a_tmp;
      tmp = 3 * i + 1;
      pivot_ahrs_DW.F.pQv[6 * i + 1] = (real32_T)b[tmp] * c_a;
      pivot_ahrs_DW.F.pQv[tmp_0 + 4] = (real32_T)d[tmp] * c_a_tmp;
      tmp = 3 * i + 2;
      pivot_ahrs_DW.F.pQv[6 * i + 2] = (real32_T)b[tmp] * c_a;
      pivot_ahrs_DW.F.pQv[tmp_0 + 5] = (real32_T)d[tmp] * c_a_tmp;
    }

    memcpy(&pivot_ahrs_DW.F.pQw[0], &e[0], 144U * sizeof(real32_T));
    pivot_ahrs_DW.F.pLinAccelPost[0] = 0.0F;
    pivot_ahrs_DW.F.pLinAccelPost[1] = 0.0F;
    pivot_ahrs_DW.F.pLinAccelPost[2] = 0.0F;
    pivot_ahrs_DW.F.pFirstTime = true;
    pivot_ahrs_DW.F.pInclinationLimit = 1.5707964F;
  }

  if (pivot_ahrs_DW.F.TunablePropsChanged) {
    pivot_ahrs_DW.F.TunablePropsChanged = false;
    pivot_ahrs_DW.F.pSensorPeriod = 0.005F;
    pivot_ahrs_DW.F.pKalmanPeriod = 0.005F;
    c_a_tmp = (real32_T)(pivot_ahrs_DW.F.GyroscopeDriftNoise +
                         pivot_ahrs_DW.F.GyroscopeNoise) * 2.5E-5F;
    c_a = (real32_T)(pivot_ahrs_DW.F.AccelerometerNoise +
                     pivot_ahrs_DW.F.LinearAccelerationNoise) + c_a_tmp;
    c_a_tmp += (real32_T)(pivot_ahrs_DW.F.MagnetometerNoise +
                          pivot_ahrs_DW.F.MagneticDisturbanceNoise);
    for (i = 0; i < 9; i++) {
      b[i] = 0;
    }

    b[0] = 1;
    b[4] = 1;
    b[8] = 1;
    memset(&pivot_ahrs_DW.F.pQv[0], 0, 36U * sizeof(real32_T));
    for (i = 0; i < 3; i++) {
      pivot_ahrs_DW.F.pQv[6 * i] = (real32_T)b[3 * i] * c_a;
      tmp_0 = (i + 3) * 6;
      pivot_ahrs_DW.F.pQv[tmp_0 + 3] = (real32_T)d[3 * i] * c_a_tmp;
      tmp = 3 * i + 1;
      pivot_ahrs_DW.F.pQv[6 * i + 1] = (real32_T)b[tmp] * c_a;
      pivot_ahrs_DW.F.pQv[tmp_0 + 4] = (real32_T)d[tmp] * c_a_tmp;
      tmp = 3 * i + 2;
      pivot_ahrs_DW.F.pQv[6 * i + 2] = (real32_T)b[tmp] * c_a;
      pivot_ahrs_DW.F.pQv[tmp_0 + 5] = (real32_T)d[tmp] * c_a_tmp;
    }
  }

  pivot_a_AHRSFilterBase_stepImpl(&pivot_ahrs_DW.F, pivot_ahrs_U.accel,
    pivot_ahrs_U.gyro, pivot_ahrs_U.mag, &c_a, &c_a_tmp, &q_c, &q_d,
    pivot_ahrs_Y.angvel);
  euler_tmp = c_a * c_a;
  euler_tmp_0 = c_a_tmp * c_a_tmp;
  euler_tmp_1 = q_c * q_c;
  euler_tmp_2 = q_d * q_d;

  /* Outport: '<Root>/euler' incorporates:
   *  MATLAB Function: '<Root>/AHRS_euler'
   */
  pivot_ahrs_Y.euler[0] = rt_atan2f_snf((c_a * c_a_tmp + q_c * q_d) * 2.0F,
    ((euler_tmp - euler_tmp_0) - euler_tmp_1) + euler_tmp_2);
  pivot_ahrs_Y.euler[1] = asinf(fminf(fmaxf((c_a * q_c - c_a_tmp * q_d) * 2.0F,
    -1.0F), 1.0F));
  pivot_ahrs_Y.euler[2] = rt_atan2f_snf((c_a * q_d + c_a_tmp * q_c) * 2.0F,
    ((euler_tmp + euler_tmp_0) - euler_tmp_1) - euler_tmp_2);
}

/* Model initialize function */
void pivot_ahrs_initialize(void)
{
  /* (no initialization code required) */
}

/*
 * File trailer for generated code.
 *
 * [EOF]
 */
