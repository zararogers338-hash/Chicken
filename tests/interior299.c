/* Standalone white-box check. Count forwarding plans without a timing threshold.
 * cc -O2 -std=c11 tests/interior299.c -o /tmp/interior299 */
#include <stdlib.h>
#include <assert.h>
#include <stdio.h>
static unsigned plans;
static void *observe(size_t n,size_t size) {
    ++plans;
    return calloc(n,size);
}
#define calloc observe
#include "../seed/kfc_heap.c"
#undef calloc

static kfc_cell m[KFC_HEAP_END];
int main(void) {
    unsigned gap=KFC_FIRST_BLOCK;
    unsigned h=gap+KFC_NURSERY_CELLS+KFC_HEADER_CELLS;
    unsigned p=h+KFC_LENGTH_OFFSET_IN_CELLS;
    unsigned end=KFC_HEAP_END-11;
    m[0]=KFC_FIRST_FRAME;
    m[m[0]]=KFC_FRAME_BASE;
    m[m[0]+1]=p;
    m[m[0]+KFC_LOCAL_MASK]=1;
    m[KFC_HIGH]=m[KFC_FRONTIER]=end;
    m[KFC_BLOCKS]=1;
    m[KFC_CELLS]=m[h]=end-h;
    m[h+1]=KFC_SCALAR;
    m[p]=end-h-KFC_HEADER_CELLS;
    unsigned bit=p-KFC_EMPTY_STRING;
    m[KFC_BITMAP+(bit>>6)]|=UINT64_C(1)<<(bit&63);
    gen.adaptive=true;
    kun298_cards.reserved_end=h;
    open_nursery(m,gap,1,0);
    kfc_suffix(m,gap);
    assert(accounted(m) && kfc_young(m));
    for(unsigned j=0;j<250;++j) {
        kfc_cell v[4]={214,KFC_SCALAR,0,0};
        assert(kun294_kfc(m,v,KFC_GEN_ALLOC|KFC_GEN_ADAPT|KFC_GEN_SAFE));
        assert(v[0]==gap+220*j+KFC_LENGTH_OFFSET_IN_CELLS);
    }
    assert(accounted(m) && m[KFC_FRONTIER]==end && m[KFC_BLOCKS]==251);
    printf("interior allocations=250 forwarding plans=%u\n",plans);
    return plans!=0;
}
