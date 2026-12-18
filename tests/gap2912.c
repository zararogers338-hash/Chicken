/* A live high array pins the tail. Only the earlier gap fits a JSON view. */
#include "../seed/kfc_heap.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
extern int kun25_json(kfc_cell *,kfc_cell *,unsigned);
enum { SITE=127|(1<<8)|(33<<14) };
static kfc_cell m[KFC_HEAP_END],before[KFC_HEAP_END];
static unsigned alloc(unsigned n) {
    kfc_cell v[4]={n,KFC_SCALAR,0,0};
    assert(kun294_kfc(m,v,KFC_ALLOC));
    return v[0];
}
static void decline(unsigned src,unsigned tag) {
    kfc_cell v[5]={src};
    memcpy(before,m,sizeof m);
    assert(!kun25_json(m,v,tag) && v[0]==src && !memcmp(before,m,sizeof m));
}
int main(void) {
    m[0]=KFC_FIRST_FRAME;
    m[m[0]]=KFC_FRAME_BASE;
    m[KFC_FRONTIER]=m[KFC_HIGH]=KFC_FIRST_BLOCK;
    unsigned gap=alloc(12000);
    const char *s="{\"x\":42}";
    unsigned src=alloc(strlen(s));
    for (unsigned j=0;s[j];j++) m[src+j+1]=(unsigned char)s[j];
    unsigned pin=alloc(KFC_HEAP_END-m[KFC_FRONTIER]-KFC_HEADER_CELLS-1);
    m[pin+m[pin]]=73;
    m[pin-1]=m[src-1]=1;
    kfc_cell dummy=0;
    assert(kun294_kfc(m,&dummy,KFC_SWEEP));
    m[KFC_SINCE_GC]=0;
    assert(m[KFC_FREE]==1 && m[KFC_BLOCKS]==2 && m[KFC_FRONTIER]==KFC_HEAP_END-1);
    decline(src,111); /* No expensive free-list walk for a one-shot document. */
    m[gap-1]=gap-KFC_LENGTH_OFFSET_IN_CELLS;
    decline(src,SITE); /* cyclic list */
    m[gap-1]=0;
    m[KFC_STEP]=1; m[KFC_SINCE_GC]=1;
    decline(src,SITE);
    m[KFC_STEP]=m[KFC_SINCE_GC]=0;
    kfc_cell v[5]={src};
    assert(kun25_json(m,v,SITE)==1 && v[0]==gap);
    assert(kfc_live(m,gap,KFC_RECORD));
    m[m[0]+1]=gap;
    m[m[0]+KFC_LOCAL_MASK]=1;
    for (unsigned j=0;j<1024;j++) {
        v[0]=src;
        assert(kun25_json(m,v,SITE)==1 && v[0]==gap);
        v[1]=1;
        assert(kun25_json(m,v,53)==1 && m[gap+1]==0 && m[gap+2]==42);
    }
    assert(m[pin+m[pin]]==73 && m[KFC_FRONTIER]==KFC_HEAP_END-1);
    assert(m[KFC_BLOCKS]==3 && m[KFC_FREE]==1 && m[KFC_SINCE_GC]==1);
    puts("PASS: 1024 parse reuses in a single validated hole, no tail growth, malformed chain and budget refusal.");
}
