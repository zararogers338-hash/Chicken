/* Measure actual KFC heap usage, excluding the already-rooted byte source. */
#include "../seed/kfc_heap.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
extern int kun24_collection(kfc_cell *,kfc_cell *,unsigned);
static kfc_cell m[KFC_HEAP_END], initial[KFC_HEAP_END];

static void measure(unsigned n) {
    memset(m,0,sizeof m);
    m[0]=KFC_FIRST_FRAME;
    m[m[0]]=KFC_FRAME_BASE;
    m[KFC_FRONTIER]=m[KFC_HIGH]=KFC_FIRST_BLOCK;
    struct kfc_arena a;
    assert(kfc_open(&a,m) && kfc_reserve(&a,1,n));
    unsigned p=kfc_alloc(&a,n,KFC_SCALAR,0);
    for(unsigned i=0;i<n;i++)m[p+1+i]=(i*7u)&255u;
    kfc_publish(&a);
    m[KFC_ROOTS]=1;
    m[KFC_ROOT_BASE]=p;
    unsigned legacy=m[KFC_CELLS];
    kfc_cell v[]={p,n};
    m[KFC_SINCE_GC]=KFC_DEFAULT_STEP;
    memcpy(initial,m,sizeof m);
    assert(!kun24_collection(m,v,80) && v[0]==p && !memcmp(initial,m,sizeof m));
    m[KFC_SINCE_GC]=0;
    assert(kun24_collection(m,v,80));
    unsigned q=v[0], compressed=m[KFC_CELLS]-legacy;
    assert(kfc_live(m,q,KFC_SCALAR) && m[q]==(n+7)/8 && compressed<legacy);
    assert(kun24_collection(m,v,82) && v[0]==n);
    for (unsigned i=0;i<n;i++) {
        v[0]=q;v[1]=i;
        assert(kun24_collection(m,v,83)==1 && v[0]==m[p+1+i]);
    }
    v[0]=q;v[1]=p;
    assert(kun24_collection(m,v,84) && v[0]==1);
    m[p+n]^=1;
    v[0]=p;v[1]=q;
    assert(kun24_collection(m,v,84) && v[0]==0);
    v[0]=q;v[1]=n;
    assert(kun24_collection(m,v,83)==2 && m[4]==n);
    printf("length=%u public=%zu packed=%zu bytes\n",n,legacy*sizeof(*m),compressed*sizeof(*m));
}
int main(void) {
    measure(2);measure(8);measure(9);measure(1024);measure(65535);
}
