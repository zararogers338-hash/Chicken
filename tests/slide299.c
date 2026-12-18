/* Exercise the relocation plan without a guest VM or the compiler. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../seed/kfc_heap.h"

static kfc_cell m[KFC_HEAP_END],before[KFC_HEAP_END];
static unsigned obj(unsigned n,unsigned kind,unsigned mask) {
    kfc_cell v[4]={n,kind,mask,0};
    assert(kun294_kfc(m,v,KFC_ALLOC));
    return (unsigned)v[0];
}
static void reject(unsigned n,unsigned src) {
    kfc_cell v[2]={src,n};
    memcpy(before,m,sizeof m);
    assert(!kun294_kfc(m,v,KFC_RESIZE|KFC_GEN_SAFE));
    assert(v[0]==src && v[1]==n && !memcmp(m,before,sizeof m));
}
int main(void) {
    unsigned frame=KFC_FIRST_FRAME;
    m[0]=frame;
    m[frame]=KFC_FRAME_BASE;
    m[KFC_HIGH]=m[KFC_FRONTIER]=KFC_FIRST_BLOCK;
    unsigned hole=obj(150000,KFC_SCALAR,0);
    unsigned first=obj(100000,KFC_REFS,0);
    obj(140000,KFC_SCALAR,0);
    unsigned b=obj(100000,KFC_SCALAR,0);
    unsigned rec=obj(3,KFC_RECORD,5);
    unsigned src=obj(3,KFC_REFS,0);
    m[hole+4]=431;
    m[first+1]=rec;
    m[first+100000]=first;
    m[b+1]=first; /* A scalar with exactly the bits of a guest address. */
    m[rec+1]=first;
    m[rec+2]=rec; /* Unmasked integer must keep its original bits. */
    m[rec+3]=b;
    m[src+1]=b;
    m[src+2]=rec;
    m[src+3]=src; /* reachable only via the resize operand */
    m[frame+1]=rec;
    m[frame+KFC_LOCAL_MASK]=1;
    m[KFC_ROOTS]=2;
    m[KFC_ROOT_BASE]=first;
    m[KFC_ROOT_BASE+1]=rec;
    m[0]=frame+2;
    m[frame+2]=frame;
    reject(260000,src);
    m[frame+2]=0;
    m[0]=frame;
    m[KFC_CH_LIVE]=1;
    reject(260000,src);
    m[KFC_CH_LIVE]=0;
    m[first+2]=b+1;
    reject(260000,src);
    m[first+2]=0;
    reject(330000,src);
    kfc_cell v[2]={src,260000};
    assert(kun294_kfc(m,v,KFC_RESIZE|KFC_GEN_SAFE));
    unsigned r=m[frame+1],a=m[KFC_ROOT_BASE],z=m[r+3],x=v[0];
    assert(a<first && r<rec && z<b && r==m[KFC_ROOT_BASE+1]);
    assert(m[r+1]==a && m[r+2]==rec && m[z+1]==first);
    assert(m[a+1]==r && m[a+100000]==a);
    assert(m[x+1]==z && m[x+2]==r && m[x+3]<src);
    assert(kfc_live(m,m[x+3],KFC_REFS) && m[m[x+3]+3]==m[x+3]);
    assert(m[x]==260000 && m[KFC_BLOCKS]==5 && m[KFC_SWEPT]==2);
    for (unsigned i=4;i<=260000;i++) assert(m[x+i]==KFC_EMPTY_STRING);
    assert(m[KFC_CYCLES]==1 && m[KFC_AUTOS]==1 && !m[KFC_FREE]);
    puts("PASS: pressure resize, exact fields, cycles, aliases, numeric lookalikes, malformed roots and atomic rejection.");
}
