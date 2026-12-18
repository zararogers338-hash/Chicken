/* Inspect the actual KFC service. Use rows that only an old object reaches.
 * No live object may change address. Refusals cannot leave partial marks. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../seed/kfc_heap.h"

static kfc_cell m[KFC_HEAP_END], snapshot[KFC_HEAP_END];

static unsigned allocate(unsigned len,unsigned kind,unsigned mask) {
    kfc_cell args[4]={len,kind,mask,0};
    assert(kun294_kfc(m,args,KFC_GEN_ALLOC));
    return (unsigned)args[0];
}
static void reject(void) {
    kfc_cell args[4]={1,KFC_SCALAR,0,0};
    memcpy(snapshot,m,sizeof m);
    assert(!kun294_kfc(m,args,KFC_GEN_ALLOC));
    assert(args[0]==1 && !memcmp(snapshot,m,sizeof m));
}

int main(void) {
    unsigned f=KFC_FIRST_FRAME;
    m[0]=f; m[f]=KFC_FRAME_BASE;
    m[KFC_FRONTIER]=m[KFC_HIGH]=KFC_FIRST_BLOCK;
    m[KFC_STEP]=4;
    unsigned holder=allocate(2,KFC_RECORD,1);
    unsigned refs=allocate(2,KFC_REFS,0);
    m[holder+1]=refs;
    m[f+1]=holder; m[f+KFC_LOCAL_MASK]=1;
    unsigned dead=allocate(1,KFC_SCALAR,0);
    m[holder+2]=dead; /* a scalar with the numeric value of a valid pointer */
    allocate(2,KFC_SCALAR,0);
    unsigned child=allocate(3,KFC_RECORD,1);
    assert(m[KFC_CYCLES]==1 && m[KFC_SWEPT]==2);
    assert(kfc_live(m,holder,KFC_RECORD) && kfc_live(m,refs,KFC_REFS));
    m[refs+1]=child; kfc_barrier(m,refs+1,child);
    unsigned leaf=allocate(2,KFC_SCALAR,0);
    m[child+1]=leaf;
    m[leaf+1]=271;
    unsigned temporary=allocate(6,KFC_SCALAR,0);
    m[KFC_ROOT_BASE]=temporary; m[KFC_ROOTS]=1;
    allocate(1,KFC_SCALAR,0);
    assert(m[KFC_SINCE_GC]==4);
    /* malformed shadow root, raised only after scanning the old edges */
    m[KFC_ROOT_BASE]=UINT64_MAX; reject();
    m[KFC_ROOT_BASE]=temporary;
    m[KFC_CH_LIVE]=1; reject(); m[KFC_CH_LIVE]=0;
    m[f]=f; reject(); m[f]=KFC_FRAME_BASE;
    m[refs+2]=child+1; kfc_barrier(m,refs+2,child+1); reject(); m[refs+2]=0;
    unsigned p=allocate(1,KFC_SCALAR,0);
    assert(m[KFC_CYCLES]==2 && m[KFC_AUTOS]==2 && m[KFC_SWEPT]==3);
    assert(kfc_live(m,child,KFC_RECORD) && kfc_live(m,leaf,KFC_SCALAR));
    assert(kfc_live(m,temporary,KFC_SCALAR) && m[leaf+1]==271);
    assert(kfc_live(m,p,KFC_SCALAR));
    m[KFC_ROOTS]=0;
    m[refs+1]=0;
    allocate(2,KFC_SCALAR,0); allocate(1,KFC_SCALAR,0); allocate(7,KFC_SCALAR,0);
    allocate(7,KFC_SCALAR,0);
    assert(m[KFC_CYCLES]==3 && kfc_live(m,child,KFC_RECORD));
    /* Canonical marker now retains just the holder and its refs array. */
    m[holder-1]=m[refs-1]=1;
    kfc_cell unused[1]={0};
    assert(kun294_kfc(m,unused,KFC_GEN_SWEEP));
    m[KFC_CYCLES]++; m[KFC_SINCE_GC]=0;
    assert(m[KFC_BLOCKS]==2 && !kfc_live(m,leaf,KFC_SCALAR));
    assert(m[holder+1]==refs && kfc_live(m,refs,KFC_REFS));
    /* Four new allocations fill the budget. The old cohort cannot protect
     * a newly allocated young object merely because the address was reused. */
    for (unsigned j=0;j<4;++j) allocate(1,KFC_SCALAR,0);
    allocate(1,KFC_SCALAR,0);
    assert(m[KFC_BLOCKS]==3 && m[KFC_CYCLES]==5);
    puts("PASS: KFC3 promotion, old-to-young references, temporary roots, reclaimed holes, rollback and major sweep.");
}

