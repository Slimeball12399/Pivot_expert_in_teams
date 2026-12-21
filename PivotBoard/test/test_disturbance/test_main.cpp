// Disturbance against the networking simulator's rules.
#include <math.h>
#include <unity.h>

#include "control/disturbance.h"
#include "protocol/wire_format.h"
#include "util/rng.h"

void setUp() {}
void tearDown() {}

void test_timing_per_level() {
    float r = 0.0F, h = 0.0F;
    Disturbance::timing(1, &r, &h);
    TEST_ASSERT_FLOAT_WITHIN(1e-5F, 1.0F, r);
    TEST_ASSERT_FLOAT_WITHIN(1e-5F, 3.5F, h);
    Disturbance::timing(5, &r, &h);
    TEST_ASSERT_FLOAT_WITHIN(1e-5F, 0.5F, r);
}

void test_one_positive_cell_at_a_time() {
    Disturbance d;
    XorShift32 rng(99U);
    uint32_t id = 0U;
    float since = 0.0F;
    int cell = -1;
    for (int i = 0; i < 100 * 120; ++i) {
        d.step(0.01F, true, 3, rng);
        since += 0.01F;
        for (int c = 0; c < 4; ++c) { TEST_ASSERT_TRUE(d.offsets()[c] >= -1e-6F); }
        if (d.id() != id) {
            if (id > 1U) { TEST_ASSERT_TRUE((since >= 3.0F - 0.02F) && (since <= 8.0F + 0.02F)); }
            id = d.id();
            since = 0.0F;
        }
        if (since > 1.0F) {
            int n = 0, which = -1;
            for (int c = 0; c < 4; ++c) {
                if (d.offsets()[c] > 1e-4F) { ++n; which = c; }
            }
            TEST_ASSERT_EQUAL_INT(1, n);
            if (since < 1.02F) {
                TEST_ASSERT_NOT_EQUAL(cell, which);
                cell = which;
            }
        }
    }
}

void test_offsets_stay_within_difficulty() {
    for (int lvl = 1; lvl <= 5; ++lvl) {
        Disturbance d;
        XorShift32 rng(1234U + lvl);
        float peak = 0.0F;
        for (int i = 0; i < 100 * 60; ++i) {
            d.step(0.01F, true, lvl, rng);
            for (int c = 0; c < 4; ++c) { peak = fmaxf(peak, fabsf(d.offsets()[c])); }
        }
        TEST_ASSERT_TRUE(peak <= wire::kDifficultyMaxBw[lvl] + 1e-5F);
        TEST_ASSERT_TRUE(peak > 0.0F);
        TEST_ASSERT_TRUE(d.id() > 1U);
    }
}

void test_eases_back_to_zero_when_inactive() {
    Disturbance d;
    XorShift32 rng(7U);
    for (int i = 0; i < 500; ++i) { d.step(0.01F, true, 5, rng); }
    for (int i = 0; i < 1000; ++i) { d.step(0.01F, false, 5, rng); }
    TEST_ASSERT_FALSE(d.nonZero());
}

void test_vector_formula() {
    Disturbance d;
    XorShift32 rng(3U);
    d.step(0.01F, false, 1, rng);
    float x = 1.0F, y = 1.0F;
    d.vector(200.0F, &x, &y);
    TEST_ASSERT_FLOAT_WITHIN(1e-5F, 0.0F, x);
    TEST_ASSERT_FLOAT_WITHIN(1e-5F, 0.0F, y);
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_timing_per_level);
    RUN_TEST(test_one_positive_cell_at_a_time);
    RUN_TEST(test_offsets_stay_within_difficulty);
    RUN_TEST(test_eases_back_to_zero_when_inactive);
    RUN_TEST(test_vector_formula);
    return UNITY_END();
}
