/* Cross-check both native instruction sequences against the exact card set. */
#include "../seed/kfc_heap.h"
#include <assert.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>

struct dispatch { unsigned char table[4096]; struct kfc_region region; };
_Static_assert(offsetof(struct dispatch,region)==4096,"test displacement");
extern void fast(struct dispatch *,kfc_cell *,kfc_cell,kfc_cell);
extern void legacy(struct dispatch *,kfc_cell *,kfc_cell,kfc_cell);

int main(void) {
    struct dispatch d={0};
    int32_t offset=4096;
    memcpy(d.table+KFC_CARD_OFFSET,&offset,sizeof offset);
    struct kfc_region *r=&d.region;
    kfc_cell m[128]={0};
    m[KFC_SINCE_GC]=1;
    unsigned count=0;
    for(unsigned edge=0;edge<64;++edge) {
        unsigned first=KFC_FIRST_BLOCK+150000+edge,last=first+65536;
        r->base=first;
        r->limit=last;
        const kfc_cell values[]={0,KFC_EMPTY_STRING,KFC_FIRST_BLOCK,KFC_FIRST_BLOCK+62,
            KFC_FIRST_BLOCK+63,first-1,first,first+1,last-1,last,last+1,KFC_HEAP_END-1,
            KFC_HEAP_END,KFC_VM_CELLS-1,UINT64_MAX};
        size_t n=sizeof values/sizeof *values;
        for(size_t i=0;i<n;++i) for(size_t j=0;j<n;++j) {
            kfc_cell dst=values[i],v=values[j],want[KFC_CARDS/64]={0};
            want[11]=3; /* an unrelated dirty card survives */
            memcpy(r->dirty,want,sizeof want);
            if(dst>=KFC_FIRST_BLOCK && dst<KFC_HEAP_END &&
               (dst<first || dst>=last) && v>=first && v<last) {
                unsigned card=(unsigned)(dst-KFC_EMPTY_STRING)>>KFC_CARD_SHIFT;
                want[card>>6]|=UINT64_C(1)<<(card&63);
            }
            fast(&d,m,dst,v);
            assert(!memcmp(r->dirty,want,sizeof want));
            memset(r->dirty,0,sizeof want); r->dirty[11]=3;
            legacy(&d,m,dst,v);
            assert(!memcmp(r->dirty,want,sizeof want));
            ++count;
        }
    }
    /* Empty nursery: a numeric lookalike cannot represent a live young edge. */
    memset(r->dirty,0,sizeof r->dirty);
    m[KFC_SINCE_GC]=0;
    fast(&d,m,KFC_FIRST_BLOCK+9,r->base+12);
    assert(!r->dirty[0]);
    printf("PASS: %u exact x86 barrier pairs, both sides of interior nurseries, empty and dirty cards.\n",count);
}
