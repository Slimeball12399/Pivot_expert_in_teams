// IBalanceAlgo: the seam between the firmware and the balancing algorithm (AdrcBalanceAlgo).
#pragma once

struct BalanceInputs {
    float roll_rad;
    float pitch_rad;
    float loads_kg[4];
    float raw_loads_kg[4];
    float dt_s;
    bool follow_cop;
    bool sp_override;
    float sp_roll_rad;
    float sp_pitch_rad;
};

struct BalanceOutputs {
    float u_roll;
    float u_pitch;
    float sp_roll_rad;
    float sp_pitch_rad;
    float est_angle_rad[2];
    float est_dist[2];
};

class IBalanceAlgo {
public:
    virtual ~IBalanceAlgo() = default;
    virtual void reset(float roll_rad, float pitch_rad) = 0;
    virtual BalanceOutputs step(const BalanceInputs& in) = 0;
};
