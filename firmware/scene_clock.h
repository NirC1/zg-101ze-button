#ifndef SCENE_CLOCK_H
#define SCENE_CLOCK_H
#include <stdint.h>

// Retained between wakes. Sample in the event loop at least once per 268 s
// counter period. The default sleepy-device long poll is 120 s. Preserve the
// fractional millisecond across raw timer rollovers without 64-bit division.
typedef struct {
    uint32_t last, ms, fraction;
} scene_clock_t;
static inline uint32_t scene_clock_step(scene_clock_t *c, uint32_t ticks) {
    const uint32_t delta = ticks - c->last;
    c->last = ticks;
    c->ms += delta / 16000u;
    c->fraction += delta % 16000u;
    if (c->fraction >= 16000u) {
        c->fraction -= 16000u;
        c->ms++;
    }
    return c->ms;
}
#endif
