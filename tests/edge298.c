#include <stdint.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../seed/kfc_heap.h"
static kfc_cell m[KFC_HEAP_END];
static kfc_cell alloc(unsigned n,unsigned type){
    kfc_cell v[4]={n,type,0,0};
    assert(kun294_kfc(m,v,KFC_GEN_ALLOC));
    return v[0];
}
int main(){
    for (unsigned offset=0;offset<64;offset++){
        memset(m,0,sizeof m);
        m[0]=KFC_FIRST_FRAME;
        m[KFC_FIRST_FRAME]=KFC_FRAME_BASE;
        m[KFC_HIGH]=m[KFC_FRONTIER]=KFC_FIRST_BLOCK;
        m[KFC_STEP]=20000;
        unsigned n=KFC_HEAP_END-KFC_FIRST_BLOCK-100-offset;
        unsigned a=alloc(n,KFC_REFS);
        assert(a);
        m[m[0]+1]=a;
        m[m[0]+KFC_LOCAL_MASK]=1;
        m[KFC_SINCE_GC]=20000;
        unsigned last=alloc(14,KFC_SCALAR);
        unsigned first=alloc(11,KFC_SCALAR);
        m[last+14]=57;
        m[first+11]=43;
        m[a+n]=last;
        m[a+1]=first;
        kfc_barrier(m,a+n,last);
        kfc_barrier(m,a+1,first);
        m[KFC_SINCE_GC]=20000;
        unsigned b=alloc(3,KFC_SCALAR);
        assert(kfc_live(m,first,KFC_SCALAR));
        assert(kfc_live(m,last,KFC_SCALAR));
        assert(kfc_live(m,a,KFC_REFS));
        assert(m[first+11]==43 && m[last+14]==57);
        assert(m[KFC_CYCLES]==2);
        assert(m[KFC_BLOCKS]==4 && b>first);
        for(unsigned i=0;i<3;i++)assert(!m[b+1+i]);
    }
    puts("ok 64 near-full nursery start alignments at both ends of >524k old reference slots");
}

