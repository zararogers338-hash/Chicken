/* Compile with seed/collection24.c and seed/kfc_heap.c. */
#include "../seed/kfc_heap.h"
#include <stdio.h>
#include <assert.h>
#include <string.h>

extern int kun24_collection(kfc_cell *,kfc_cell *,unsigned);
static kfc_cell heap[KFC_HEAP_END], before[KFC_HEAP_END];
static unsigned alloc(unsigned n,unsigned kind,unsigned mask,unsigned gen) {
    kfc_cell args[4]={n,kind,mask,0};
    assert(kun294_kfc(heap,args,gen?KFC_GEN_ALLOC:KFC_ALLOC));
    return (unsigned)args[0];
}
static void reject(unsigned op,kfc_cell *args) {
    memcpy(before,heap,sizeof heap);
    assert(!kun24_collection(heap,args,op));
    assert(!memcmp(before,heap,sizeof heap));
}
static void run(unsigned gen) {
    kfc_cell *m=heap;
    memset(m,0,sizeof heap);
    memset(&kun298_cards,0,sizeof kun298_cards);
    m[0]=KFC_FIRST_FRAME;
    m[m[0]]=KFC_FRAME_BASE;
    m[KFC_HIGH]=m[KFC_FRONTIER]=KFC_FIRST_BLOCK;
    unsigned src=alloc(8,KFC_SCALAR,0,gen);
    unsigned q=alloc(2,KFC_RECORD,1,gen);
    m[q+1]=src; m[q+2]=2;
    m[src+1]=31; m[src+2]=73;
    m[m[0]+1]=q;
    m[m[0]+KFC_LOCAL_MASK]=1;
    if (gen) {
        m[KFC_STEP]=2;
        alloc(1,KFC_SCALAR,0,gen);
        assert(q<kun298_cards.base);
    }
    kfc_cell list[2]={q,50000};
    m[KFC_STEP]=3;
    reject(90+gen,list);
    m[KFC_STEP]=0;
    kfc_cell too_big[2]={q,400000};
    reject(90+gen,too_big);
    unsigned start=(unsigned)m[KFC_FRONTIER];
    memset(m+start,0x5a,65542*sizeof(*m));
    m[KFC_HIGH]=start+65542;
    kfc_cell count=m[KFC_BLOCKS];
    assert(kun24_collection(m,list,90+gen));
    unsigned data=(unsigned)m[q+1];
    assert(m[data]==65536 && m[q+2]==2 && m[data+1]==31 && m[data+2]==73);
    assert(m[KFC_BLOCKS]==count+1 && kfc_live(m,data,KFC_SCALAR));
    for (unsigned i=3;i<=50002;i++) m[data+i]=i;
    for (unsigned i=50003;i<=65536;i++) assert(m[data+i]==0);
    m[q+2]=50002;
    if (gen) {
        unsigned bit=(q+1-KFC_EMPTY_STRING)>>KFC_CARD_SHIFT;
        assert(kun298_cards.dirty[bit>>6]&(UINT64_C(1)<<(bit&63)));
        alloc(1,KFC_SCALAR,0,gen);
        assert(kfc_live(m,data,KFC_SCALAR) && m[data+50002]==50002);
    }
    kfc_cell invalid[4]={2,8,0,0};
    reject(92+gen,invalid);
    kfc_cell packet[6]={4,6,81,q,KFC_EMPTY_STRING,29};
    m[KFC_STEP]=m[KFC_SINCE_GC];
    reject(92+gen,packet);
    m[KFC_STEP]=0;
    assert(kun24_collection(m,packet,92+gen));
    unsigned p=(unsigned)packet[0];
    assert(kfc_live(m,p,KFC_RECORD) && m[p-3]==6 && m[p]==4);
    assert(!memcmp(m+p+1,packet+2,4*sizeof(*m)));
    assert(m[KFC_ROOTS]==2 && m[KFC_ROOT_BASE]==p && m[KFC_ROOT_BASE+1]==q);
    assert(m[KFC_HOLD]==q && m[3]==3 && m[4]==4 && m[5]==29);
}
int main(void) {
    run(0);run(1);
    puts("PASS: single list backing allocation, prefix copy and suffix clearing, old list barrier, exact record masks, roots and rejection.");
}
