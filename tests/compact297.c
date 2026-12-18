/* Compare actual KFC heap deltas, with an identical input already rooted.
 * Calls use the real production dispatch, no simulation of allocation sizes. */
#include "../seed/kfc_heap.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
extern int kun25_json(kfc_cell *,kfc_cell *,unsigned);
static kfc_cell m[KFC_HEAP_END], initial[KFC_HEAP_END];

static void measure(const char *name,const char *source) {
    memset(m,0,sizeof m);
    m[0]=KFC_FIRST_FRAME;
    m[m[0]]=KFC_FRAME_BASE;
    m[KFC_FRONTIER]=m[KFC_HIGH]=KFC_FIRST_BLOCK;
    struct kfc_arena arena;
    assert(kfc_open(&arena,m));
    unsigned n=(unsigned)strlen(source), src=kfc_alloc(&arena,n,KFC_SCALAR,0);
    for (unsigned i=0;i<n;i++) m[src+1+i]=(unsigned char)source[i];
    kfc_publish(&arena);
    m[KFC_ROOTS]=1; m[KFC_ROOT_BASE]=src;
    memcpy(initial,m,sizeof m);
    unsigned nblocks[2], bytes[2],nodes[2];
    for(unsigned j=0;j<2;j++) {
        memcpy(m,initial,sizeof m);
        kfc_cell v[6]={src};
        assert(kun25_json(m,v,j?46:45));
        unsigned result=v[0], doc=m[result+2];
        assert(kfc_live(m,result,KFC_RECORD) && !m[result+1] && kfc_live(m,doc,KFC_RECORD));
        nodes[j]=(unsigned)m[doc+8];
        nblocks[j]=(unsigned)(m[KFC_BLOCKS]-initial[KFC_BLOCKS]);
        bytes[j]=(unsigned)(m[KFC_CELLS]-initial[KFC_CELLS])*sizeof(kfc_cell);
        if (j) {
            v[0]=doc;v[1]=0;v[2]=5;
            memcpy(v+3,"value",5);
            assert(kun25_json(m,v,51) && v[0]<nodes[j]);
            v[1]=v[0];v[0]=doc;
            assert(kun25_json(m,v,48) && !m[v[0]+1] && m[v[0]+2]==42);
            v[0]=doc;v[1]=0;
            assert(kun25_json(m,v,50) && v[0]>=2);
            v[0]=doc;v[1]=UINT64_MAX;
            assert(kun25_json(m,v,48) && m[v[0]+1]==1 && kfc_string(m,m[v[0]+3]));
            assert(m[KFC_BLOCKS]==initial[KFC_BLOCKS]+nblocks[1]);
        }
    }
    assert(nodes[0]==nodes[1] && nblocks[1]<nblocks[0] && bytes[1]<bytes[0]);
    printf("%s %u %u %u %u %u %u\n",name,n,nodes[0],nblocks[0],nblocks[1],bytes[0],bytes[1]);
    /* The failed reservation must not even set a mark. */
    memcpy(m,initial,sizeof m);
    m[KFC_SINCE_GC]=KFC_DEFAULT_STEP-1;
    memcpy(initial,m,sizeof m);
    kfc_cell v[]={src,0,0};
    assert(!kun25_json(m,v,46) && v[0]==src && !memcmp(initial,m,sizeof m));
    m[KFC_SINCE_GC]=0;
    m[src+1]|=256;
    assert(!kun25_json(m,v,46) && v[0]==src);
}
int main(void) {
    measure("short","{\"name\":\"bird\",\"value\":42}");
    measure("nested","{\"rows\":[{\"label\":\"\\u9e21\",\"n\":-9},{\"s\":\"\\ud83d\\udc14\",\"q\":[true,null,1.25]}],\"value\":42}");
    measure("wide","{\"a\":1,\"b\":2,\"c\":3,\"d\":4,\"e\":5,\"f\":6,\"g\":7,\"h\":8,\"i\":9,\"j\":10,\"k\":11,\"l\":12,\"m\":13,\"n\":14,\"o\":15,\"p\":16,\"q\":17,\"r\":18,\"s\":19,\"t\":20,\"u\":21,\"v\":22,\"w\":23,\"value\":42}");
}
