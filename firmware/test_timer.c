#include <assert.h>
#include <stdio.h>
#include "scene_clock.h"
int main(void) {
    for (unsigned phase = 0; phase < 16000; ++phase) {
        uint32_t t = UINT32_MAX - 8000000 + phase;
        scene_clock_t clk = {t, UINT32_MAX - 700, phase};
        uint32_t start = clk.ms;
        assert(scene_clock_step(&clk, t + 999u*16000) - start == 999);
        assert(scene_clock_step(&clk, t + 1000u*16000) - start == 1000);
        assert(scene_clock_step(&clk, t + 10000u*16000) - start == 10000);
    }
    uint64_t expected = 0;
    scene_clock_t c = {0};
    for (unsigned i = 0; i < 100000; ++i) {
        expected += 120000u * 16000u + i;
        assert(scene_clock_step(&c, (uint32_t)expected) == (uint32_t)(expected/16000u));
    }
    puts("Clock tests passed (16000 phases and 100000 wake intervals)");
}
