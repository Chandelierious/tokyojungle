#ifndef TJ_VBLANK_CADENCE_H
#define TJ_VBLANK_CADENCE_H

#include <stdint.h>
#include <stdlib.h>

typedef struct TjVBlankCadence {
    uint64_t deadline;
    uint64_t whole_step;
    uint32_t step_remainder;
    uint32_t remainder_accumulator;
    uint32_t rate;   /* emulated VBlanks per second */
} TjVBlankCadence;

/* TJ_VBLANK_HZ=<30..480> (experiment): emulated VBlanks per second. The
 * runtime's display VBlank source reads the same switch, so a display whose
 * refresh is a multiple of the rate stays display-locked. The game derives
 * its time step from the real clock (guest 0x00BCB764, v1.01), so most logic
 * keeps its speed; anything it counts in frames does not. Unset or out of
 * range: 60. */
static inline uint32_t tj_vblank_cadence_parse_hz(const char* request)
{
    if (!request || !*request) return 60;
    char* end = NULL;
    const unsigned long value = strtoul(request, &end, 10);
    return (end && !*end && value >= 30 && value <= 480) ? (uint32_t)value : 60;
}

static inline uint32_t tj_vblank_cadence_hz(void)
{
    static uint32_t hz = 0;
    if (!hz) hz = tj_vblank_cadence_parse_hz(getenv("TJ_VBLANK_HZ"));
    return hz;
}

/* Deadlines after N advances are start + floor(N * frequency / rate). */
static inline void tj_vblank_cadence_init_rate(TjVBlankCadence* cadence,
                                              uint64_t now,
                                              uint64_t frequency,
                                              uint32_t rate)
{
    if (rate < 30 || rate > 480) rate = 60;
    if (frequency < rate) frequency = 1000;
    cadence->deadline = now;
    cadence->whole_step = frequency / rate;
    cadence->step_remainder = (uint32_t)(frequency % rate);
    cadence->remainder_accumulator = 0;
    cadence->rate = rate;
}

static inline void tj_vblank_cadence_init(TjVBlankCadence* cadence,
                                         uint64_t now,
                                         uint64_t frequency)
{
    tj_vblank_cadence_init_rate(cadence, now, frequency, tj_vblank_cadence_hz());
}

static inline int tj_vblank_cadence_due(const TjVBlankCadence* cadence,
                                        uint64_t now)
{
    return (int64_t)(now - cadence->deadline) >= 0;
}

static inline void tj_vblank_cadence_advance(TjVBlankCadence* cadence)
{
    cadence->deadline += cadence->whole_step;
    cadence->remainder_accumulator += cadence->step_remainder;
    if (cadence->remainder_accumulator >= cadence->rate) {
        ++cadence->deadline;
        cadence->remainder_accumulator -= cadence->rate;
    }
}

/* Match the old `next_tick = now` cap recovery and restart its phase. */
static inline void tj_vblank_cadence_resync(TjVBlankCadence* cadence,
                                            uint64_t now)
{
    cadence->deadline = now;
    cadence->remainder_accumulator = 0;
}

/* A runtime source failure changes units. Rebase and wait one period before
 * resuming so the fallback does not invent an immediate extra VBlank. */
static inline void tj_vblank_cadence_rearm_after_clock_switch(
    TjVBlankCadence* cadence, uint64_t now, uint64_t frequency)
{
    tj_vblank_cadence_init(cadence, now, frequency);
    tj_vblank_cadence_advance(cadence);
}

#endif
