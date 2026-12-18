/* Validate split reservation at each interior collection point. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../seed/kfc_heap.h"
extern int kun25_json(kfc_cell *,kfc_cell *,unsigned);
static kfc_cell m[KFC_HEAP_END], saved[KFC_HEAP_END];

int main(void) {
    const char *s="{\"k\":[0,\"\\uD83D\\uDC14\",false],\"b\":true}";
    m[0]=KFC_FIRST_FRAME;
    m[m[0]]=KFC_FRAME_BASE;
    m[KFC_FRONTIER]=m[KFC_HIGH]=KFC_FIRST_BLOCK;
    struct kfc_arena a;
    assert(kfc_open(&a,m));
    unsigned src=kfc_alloc(&a,strlen(s),KFC_SCALAR,0);
    for(unsigned i=0;s[i];i++)m[src+i+1]=(unsigned char)s[i];
    kfc_alloc(&a,37,KFC_SCALAR,0); /* unreachable */
    kfc_publish(&a);
    m[KFC_ROOTS]=1;
    m[KFC_ROOT_BASE]=src;
    memcpy(saved,m,sizeof m);
    kfc_cell v[3]={src,0,0};
    assert(kun25_json(m,v,32));
    unsigned blocks=(unsigned)m[KFC_BLOCKS]-2;
    for(unsigned left=1;left<blocks;left++) {
        memcpy(m,saved,sizeof m);
        m[KFC_SINCE_GC]=KFC_DEFAULT_STEP-left;
        v[0]=src;
        assert(!kun25_json(m,v,32));
        assert(kun25_json(m,v,45));
        kfc_cell d=m[v[0]+2];
        assert(m[d+8]==6 && m[d+1]==src && m[KFC_CYCLES]==1 && m[KFC_AUTOS]==1);
        assert(m[KFC_SINCE_GC]==blocks-left && m[KFC_BLOCKS]==blocks+1);
        assert(m[KFC_SWEPT]==1 && kfc_live(m,d,KFC_RECORD) && kfc_string(m,src));
    }
    memcpy(m,saved,sizeof m);
    m[KFC_SINCE_GC]=KFC_DEFAULT_STEP-1;
    m[m[0]+KFC_LOCAL_MASK]=3; m[m[0]+1]=src; m[m[0]+2]=UINT64_MAX;
    memcpy(saved,m,sizeof m);
    v[0]=src;
    assert(!kun25_json(m,v,45) && v[0]==src && !memcmp(m,saved,sizeof m));
    m[KFC_SINCE_GC]=0;
    for(unsigned i=0;i<strlen(s);i++){
        kfc_cell c=m[src+1+i];
        m[src+1+i]=c | (UINT64_C(1) << (8+(i%56)));
        assert(!kun25_json(m,v,45) && v[0]==src);
        m[src+1+i]=c;
    }
    puts("PASS: validated UTF-8 cell packing, all JSON allocation boundaries and failure rollback.");
}
