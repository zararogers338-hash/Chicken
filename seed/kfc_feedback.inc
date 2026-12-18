/* Preview 10. Monotonic sampling only at collection boundaries. The
 * untraced fixed/legacy modes make no clock calls. */
#include <time.h>
#ifndef CLOCK_MONOTONIC
/* Linux x86-64, including strict C11 translation units which include
 * kfc_heap.c after a libc header has already selected its feature set. */
extern int clock_gettime(int,struct timespec *);
#define CLOCK_MONOTONIC 1
#endif

__attribute__((used)) static const char feedback_capability[]="KFC2910_FEEDBACK_V1";
enum { PAUSE_GOAL_NS=250000, MAX_MINOR_RUN=15 };
struct gc_samples {
    uint64_t resume, pause, total, maximum, mutator;
    unsigned minor_ns,major_ns,rate,slow,hold,rebudget;
};
static struct gc_samples sample;

static inline uint64_t gc_clock(bool active) {
    struct timespec t;
    if (!active || clock_gettime(CLOCK_MONOTONIC,&t)) return 0;
    return (uint64_t)t.tv_sec*1000000000u+(unsigned)t.tv_nsec;
}
static unsigned smooth(unsigned old,unsigned value) {
    return old ? (unsigned)((3ULL*old+value+2)/4) : value;
}
/* Rate in MiB/s uses the interval between collections, excluding the
 * previous trace write. Ignore scheduling gaps when smoothing feedback. */
static void gc_sample(uint64_t begin,uint64_t end,unsigned used,bool major) {
    sample.pause=sample.mutator=0;
    if (!begin || end<begin) { sample.resume=0; return; }
    uint64_t pause=end-begin;
    sample.pause=pause;
    sample.total+=pause;
    if (pause>sample.maximum) sample.maximum=pause;
    if (sample.resume && begin>sample.resume) {
        sample.mutator=begin-sample.resume;
        if (used && used<=KFC_NURSERY_MAX && sample.mutator<100000000) {
            uint64_t rate=(uint64_t)used*1000000000/131072/sample.mutator;
            sample.rate=smooth(sample.rate,rate>65535?65535:(unsigned)rate);
        }
    }
    sample.resume=end;
    unsigned ns=pause>10000000?10000000:(unsigned)pause;
    if (major) sample.major_ns=smooth(sample.major_ns,ns);
    else sample.minor_ns=smooth(sample.minor_ns,ns);
}
static void gc_finish(uint64_t start,unsigned used,bool major) {
    if (start) gc_sample(start,gc_clock(true),used,major);
}

/* When tracing a large stable old set costs much more than a minor
 * collection, amortize the next full trace across a longer run. Pressure,
 * strong promotion and long minors always win over this extension. */
static unsigned minor_limit(void) {
    if (!gen.feedback || sample.minor_ns>=PAUSE_GOAL_NS ||
        gen.survival>10 || gen.cells>=KFC_NURSERY_MAX ||
        gen.old>=1536 || gen.cells<4096 || !sample.minor_ns ||
        sample.major_ns<4*sample.minor_ns || sample.rate<32)
        return GEN_MAX_MINORS;
    return MAX_MINOR_RUN;
}

static bool growth_ok(void) {
    return !gen.feedback || (!sample.hold &&
            (sample.minor_ns<=PAUSE_GOAL_NS || gen.survival<=5));
}

static void adjust_target(unsigned value) {
    if (value<KFC_NURSERY_MIN) value=KFC_NURSERY_MIN;
    if (value>KFC_NURSERY_MAX) value=KFC_NURSERY_MAX;
    if (gen.target!=value) {
        gen.target=value;
        gen.adjustments++;
    }
    gen.streak_low=0;
}

static void adapt(unsigned used,unsigned live,unsigned capacity) {
    if (!used || !capacity || used>KFC_NURSERY_MAX) return;
    gen.survival=(unsigned)((uint64_t)100*live/used);
    if (!gen.adaptive) return;
    unsigned before=gen.target;
    gen.average=smooth(gen.average,used);
    if (gen.feedback) {
        /* Two costly minors, with real promotion, justify a smaller target.
         * Avoid reacting to a single preemption, or making cheap high-rate
         * churn more expensive by scheduling more collections. */
        if (sample.hold) --sample.hold;
        if (sample.pause>PAUSE_GOAL_NS && gen.survival>10) {
            if (++sample.slow>=2) {
                sample.slow=0;
                sample.hold=3;
                adjust_target(before/2);
                ++sample.rebudget;
                return;
            }
        } else sample.slow=0;
        if (sample.hold) return;
        /* A fast producer with cheap, low-survival collections may grow
         * earlier than the occupancy-only policy. Ignore short tails. */
        if (sample.rate>=1024 && sample.minor_ns<PAUSE_GOAL_NS/4 &&
            gen.survival<=10 && capacity>=before && used*8>=before*5) {
            adjust_target(before*2);
            return;
        }
    }
    if (capacity>=before*3/4 && used*4>=capacity*3) {
        gen.streak_low=0;
        if (gen.survival<=60 && growth_ok()) adjust_target(before*2);
    } else if (gen.average*3<before && used*3<before) {
        unsigned delay=gen.feedback && sample.rate>512 && used*8>before ? 5 : 2;
        if (++gen.streak_low>=delay) adjust_target(before/2);
    } else gen.streak_low=0;
}
