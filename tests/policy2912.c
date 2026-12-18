/* Standalone deterministic boundary checks for the P12 nursery policy. */
#include <assert.h>
#include <stdio.h>
#include "../seed/kfc_heap.c"
static kfc_cell heap[KFC_HEAP_END];
static void setup(void) {
    memset(heap,0,sizeof heap);
    memset(&kun298_cards,0,sizeof kun298_cards);
    memset(&gen,0,sizeof gen);
    heap[0]=KFC_FIRST_FRAME;
    heap[heap[0]]=KFC_FRAME_BASE;
    heap[KFC_HIGH]=heap[KFC_FRONTIER]=KFC_FIRST_BLOCK;
    gen.adaptive=gen.feedback=true;
    sample=(struct gc_samples){.pause=1000};
    policy_reset(true);
    open_nursery(heap,KFC_FIRST_BLOCK,0,0);
}
int main(void) {
    setup();
    for (int i=0;i<4;i++) {
        unsigned n=kun298_cards.object_budget;
        policy_after_minor(heap,n*15,n);
    }
    assert(kfc_budget(heap,true)==2048 && kfc_budget(heap,false)==512);
    assert(policy.raises==2);
    heap[KFC_STEP]=3;
    assert(kfc_budget(heap,true)==3);
    heap[KFC_STEP]=0;
    gen.survival=48;
    policy_after_minor(heap,2048*15,2048);
    assert(kfc_budget(heap,true)==1024);
    gen.survival=5;
    sample.pause=PAUSE_GOAL_NS+1;
    policy_after_minor(heap,1024*15,1024);
    assert(kfc_budget(heap,true)==512 && policy.cuts==2);

    setup();
    struct kfc_arena a;
    assert(kfc_open(&a,heap) && a.young);
    unsigned base=kun298_cards.base;
    gen.target=8192;
    kun298_cards.limit=base+8192;
    heap[KFC_STEP]=3;
    assert(!kfc_reserve(&a,4,10000));
    heap[KFC_STEP]=0;
    assert(!kfc_reserve(&a,1,KFC_NURSERY_MAX));
    assert(kun298_cards.limit==base+8192 && !policy.extensions);
    kun298_cards.reserved_end=base+10020;
    assert(!kfc_reserve(&a,4,10000));
    assert(kun298_cards.limit==base+8192);
    kun298_cards.reserved_end=base+10030;
    assert(kfc_reserve(&a,4,10000) && policy.batches==1);
    assert(kun298_cards.limit==base+10024);
    kun298_cards.reserved_end=0;
    assert(kfc_reserve(&a,1,32768));
    assert(kun298_cards.limit==base+65536);
    kun298_cards.sealed=true;
    assert(!kfc_reserve(&a,1,70000));
    assert(kun298_cards.limit==base+65536);
    kun298_cards.sealed=false;
    policy_reset(false);
    assert(!kfc_reserve(&a,1,70000));
    assert(!policy.extensions);

    setup();
    unsigned salt=43;
    for (unsigned count=32;count<=GEN_WORK;count*=2) {
        struct census c={.young=count*15,.n=count};
        for (unsigned i=0;i<count;i++) gen.live[i]=base+5+15*((i*salt)&(count-1));
        order_promotions(&c);
        for (unsigned i=0;i<count;i++) assert(gen.live[i]==base+5+15*i);
    }
    assert(policy.dense==9);
    puts("PASS: budget growth, survival and pause limits, explicit steps, suffix boundary, header accounting and 8192 promotions.");
}
