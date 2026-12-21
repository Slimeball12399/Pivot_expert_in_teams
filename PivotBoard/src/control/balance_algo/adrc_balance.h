// IBalanceAlgo over the generated ADRC. The generated code is a singleton (pivot_adrc_DW), so
// each axis swaps its own state in around each step, as lib/control/main_loop_example.c does.
// The control core always passes the setpoint (sp_override); it is clamped to +/-MAX_TILT_DEG.
#pragma once

#include "control/balance_algo/balance_algo.h"

extern "C" {
#include "pivot_adrc_ert_rtw/pivot_adrc.h"
}

struct AdrcTuning {
    float b0;
    float wc;
    float wo;
    float umax;
};

class AdrcBalanceAlgo final : public IBalanceAlgo {
public:
    AdrcBalanceAlgo(const AdrcTuning& roll, const AdrcTuning& pitch, float ts_s);
    void reset(float roll_rad, float pitch_rad) override;
    BalanceOutputs step(const BalanceInputs& in) override;

private:
    struct Axis {
        DW_pivot_adrc_T state;
        ExtU_pivot_adrc_T in;
    };
    static void initAxis(Axis* ax, const AdrcTuning& t, float ts);
    static float stepAxis(Axis* ax, float setpoint, float measured);

    Axis roll_;
    Axis pitch_;
};
