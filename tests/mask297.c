#include "../seed/kfc_heap.h"
#include <assert.h>
#include <string.h>
#include <stdio.h>

int kun25_json(kfc_cell *,kfc_cell *,unsigned);
static kfc_cell m[KFC_HEAP_END];

static unsigned allocate(unsigned length) {
    kfc_cell v[]={length,KFC_SCALAR,0,0};
    assert(kun294_kfc(m,v,KFC_GEN_ALLOC));
    return (unsigned)v[0];
}

int main(void) {
    unsigned frame=KFC_FIRST_FRAME;
    m[0]=frame; m[frame]=KFC_FRAME_BASE;
    m[KFC_HIGH]=m[KFC_FRONTIER]=KFC_FIRST_BLOCK;
    m[KFC_STEP]=50;
    const char *text="[42,null,1.25,9223372036854775808,-9223372036854775808]";
    unsigned src=allocate(strlen(text));
    for(unsigned i=0;text[i];++i)m[src+i+1]=(unsigned char)text[i];
    kfc_cell v[5]={src};
    assert(kun25_json(m,v,46));
    unsigned ok=(unsigned)v[0],doc=(unsigned)m[ok+2];
    assert(m[doc-3]==124 && m[ok-3]==6);
    m[frame+KFC_LOCAL_MASK]=1;
    m[frame+1]=ok;
    m[KFC_SINCE_GC]=50;
    unsigned toss=allocate(200);
    assert(kfc_live(m,src,KFC_SCALAR) && kfc_live(m,doc,KFC_RECORD));
    for(unsigned k=4;k<=7;++k)assert(kfc_string(m,m[doc+k]));
    m[frame+1]=doc;
    /* An apparent pointer in the numeric field is not a root. Stress
     * the independent scratch error mask with a new synthetic child. */
    unsigned link=allocate(23);
    m[doc+2]=toss;
    m[doc+3]=link; kfc_barrier(m,doc+3,link);
    m[KFC_SINCE_GC]=50;
    allocate(201);
    assert(!kfc_live(m,toss,KFC_SCALAR));
    assert(kfc_live(m,link,KFC_SCALAR));
    unsigned order[]={2,1,3,5,4,1},why[]={1,0,2,0,3,0};
    for(unsigned i=0;i<6;i++) {
        v[0]=doc;v[1]=order[i];
        assert(kun25_json(m,v,48));
        assert(v[0]==doc&&m[doc+1]==(why[i]!=0));
        if(why[i]) assert(m[doc+3]==m[doc+4+why[i]]);
        else assert(!m[doc+3] && m[doc+2]==(order[i]==1 ? 42 : UINT64_C(1)<<63));
        m[KFC_SINCE_GC]=50;
        if(i<5)allocate(100+i);
    }
    assert(m[KFC_CYCLES]==7 && m[KFC_AUTOS]==7);
    puts("PASS: exact compact JSON masks, promoted scratch old/new edge, integer/diagnostics alternate through 7 minor cycles.");
}

