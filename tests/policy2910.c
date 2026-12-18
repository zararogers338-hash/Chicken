/* Standalone deterministic policy tests, independent of host scheduling. */
#include <assert.h>
#include <stdio.h>
#include "../seed/kfc_heap.c"

static void reset_policy(void) {
    gen.adaptive=gen.feedback=true;
    gen.target=KFC_NURSERY_CELLS;
    gen.average=gen.streak_low=gen.adjustments=gen.survival=0;
    gen.cells=16384;
    gen.old=8;
    sample=(struct gc_samples){.resume=1000000};
}
int main(void) {
    reset_policy();
    gc_sample(1250000,1252000,32768,false);
    assert(sample.pause==2000 && sample.rate==1000 && sample.mutator==250000);
    assert(sample.total==2000 && sample.maximum==2000);
    assert(minor_limit()==7);
    gc_sample(1253000,1273000,0,true);
    assert(sample.major_ns==20000 && sample.total==22000 && minor_limit()==15);
    gen.survival=11;
    assert(minor_limit()==7);
    gen.survival=0;
    gen.cells=KFC_NURSERY_MAX;
    assert(minor_limit()==7);
    gc_sample(1300000,1200000,8192,false);
    assert(!sample.pause && !sample.resume && sample.total==22000);
    reset_policy();
    gc_sample(1100000,1100400,42000,false);
    adapt(42000,400,65536);
    assert(gen.target==131072 && sample.rate>=1024);
    reset_policy();
    gc_sample(201000000,201000400,42000,false);
    adapt(42000,400,65536);
    assert(!sample.rate && gen.target==65536);
    reset_policy();
    for (unsigned i=0;i<2;i++) {
        gc_sample(1100000+i*500000,1400000+i*500000,50000,false);
        adapt(50000,15000,65536);
        if (!i) assert(gen.target==65536);
    }
    assert(gen.target==32768 && sample.rebudget==1 && !growth_ok());
    adapt(31000,10,32768);
    assert(gen.target==32768 && !growth_ok());
    reset_policy();
    gen.feedback=false;
    gc_sample(1100000,1100400,42000,false);
    adapt(42000,400,65536);
    assert(gen.target==65536 && minor_limit()==7);
    puts("PASS: monotonic intervals, idle gaps, early growth, pause backoff, hysteresis and major cadence.");
}
