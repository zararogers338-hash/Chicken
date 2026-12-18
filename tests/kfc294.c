/* Verify both the original JSON trampoline and direct KFC service.
 * This oracle checks heap invariants by inspecting cells outside the guest. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../seed/kfc_heap.h"

extern int kun25_json(kfc_cell *,kfc_cell *,unsigned);
typedef int (*entry)(kfc_cell *,kfc_cell *,unsigned);
static kfc_cell heap[KFC_HEAP_END], saved[KFC_HEAP_END];

static void reject(entry call, kfc_cell *v, unsigned op) {
    kfc_cell prior[4];
    memcpy(saved,heap,sizeof heap);
    memcpy(prior,v,sizeof prior);
    assert(!call(heap,v,op));
    assert(!memcmp(saved,heap,sizeof heap) && !memcmp(prior,v,sizeof prior));
}

static int live(kfc_cell p) {
    unsigned i=p-KFC_EMPTY_STRING;
    return (heap[KFC_BITMAP+i/64]>>(i%64))&1;
}

static void check(entry call) {
    memset(heap,0,sizeof heap);
    heap[0]=KFC_FIRST_FRAME;
    heap[KFC_FRONTIER]=heap[KFC_HIGH]=KFC_FIRST_BLOCK;
    kfc_cell v[4]={3,KFC_SCALAR,0,0};
    assert(call(heap,v,KFC_ALLOC));
    kfc_cell p=v[0];
    assert(live(p) && heap[p]==3 && heap[KFC_BLOCKS]==1);
    heap[p+2]=72;
    v[1]=11;
    assert(call(heap,v,KFC_RESIZE));
    kfc_cell q=v[0];
    assert(live(p) && live(q) && heap[q]==11 && heap[q+2]==72 && heap[q+11]==0);
    assert(heap[KFC_BLOCKS]==2);
    heap[q-1]=1;
    assert(call(heap,v,KFC_SWEEP));
    assert(!live(p) && live(q) && heap[q-1]==0 && heap[KFC_BLOCKS]==1);
    assert(heap[KFC_FREE]==1 && heap[KFC_SWEPT]==1);
    assert(call(heap,v,KFC_SWEEP));
    assert(!live(q) && heap[KFC_FRONTIER]==KFC_FIRST_BLOCK && heap[KFC_FREE]==0);
    assert(heap[KFC_BLOCKS]==0 && heap[KFC_CELLS]==0 && heap[KFC_SWEPT]==2);
    v[0]=3; v[1]=KFC_SCALAR;
    heap[KFC_STEP]=heap[KFC_SINCE_GC];
    reject(call,v,KFC_ALLOC);
    heap[KFC_STEP]=0;
    assert(call(heap,v,KFC_ALLOC) && v[0]==p && heap[p+2]==0);
    heap[KFC_FIRST_BLOCK]=0;
    reject(call,v,KFC_SWEEP);
    v[0]=KFC_LENGTH_LIMIT;
    reject(call,v,KFC_ALLOC);
    v[0]=KFC_EMPTY_STRING;
    reject(call,v,KFC_RESIZE);
}

int main(void) {
    check(kun294_kfc);
    check(kun25_json);
    kfc_cell v[4]={0};
    reject(kun294_kfc,v,32);
    puts("PASS: KFC direct and legacy entries agree on allocation, resizing, sweep, tail reuse and untouched fallback.");
}
