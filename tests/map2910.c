/* Compare every guest word and the published prefix against Preview 9's
 * ordered batch, including collisions, duplicate objects and resizes. */
#include <assert.h>
#include <stdio.h>
#include "../seed/collection24.c"

enum { N=3500, EVENTS=24000 };
static cell baseline[KFC_HEAP_END], indexed[KFC_HEAP_END], objects[N];
static cell alloc_block(unsigned type,unsigned n,unsigned mask) {
    cell args[]={n,type,mask,0};
    assert(kun294_kfc(baseline,args,KFC_ALLOC));
    return args[0];
}
static void compare(cell map,cell events,unsigned first,unsigned end,unsigned expected,cell delta) {
    cell a[12]={map,events,0,delta,first,end,1,0,0,MAP_IADD,1,0},b[12];
    memcpy(b,a,sizeof a);
    assert(kun24_collection(baseline,a,MAP_BATCH));
    assert(kun24_collection(indexed,b,MAP_INDEX_BATCH));
    assert(!memcmp(a,b,sizeof a));
    assert(a[4]==expected);
    assert(!memcmp(baseline,indexed,sizeof baseline));
}
int main(void) {
    cell *m=baseline;
    m[0]=KFC_FIRST_FRAME;
    m[m[0]]=KFC_FRAME_BASE;
    m[KFC_HIGH]=m[KFC_FRONTIER]=KFC_FIRST_BLOCK;
    m[KFC_STEP]=50000;
    cell map=alloc_block(KFC_RECORD,5,13);
    m[map+1]=alloc_block(KFC_SCALAR,8,0);
    m[map+3]=alloc_block(KFC_REFS,8,0);
    m[map+4]=alloc_block(KFC_SCALAR,8,0);
    for (unsigned i=1;i<=8;i++) m[m[map+3]+i]=KFC_EMPTY_STRING;
    for (unsigned i=0;i<N;i++) {
        unsigned x=i%3211;
        cell p=objects[i]=alloc_block(KFC_SCALAR,6,0);
        /* The final byte cancels low hash bits, including across NULs. */
        m[p+1]='x';m[p+2]=0;m[p+3]='Z';m[p+4]=x>>8;m[p+5]=x&255;
        m[p+6]=(255-m[p+5]-m[p+4])&255;
    }
    cell events=alloc_block(KFC_REFS,EVENTS,0);
    for (unsigned i=0;i<EVENTS;i++) m[events+i+1]=objects[(i*1217)%N];
    m[events+201]=KFC_EMPTY_STRING;
    memcpy(indexed,m,sizeof indexed);
    compare(map,events,0,512,512,3);
    compare(map,events,512,1000,1000,7);
    /* A tombstone forces normal probing until the next complete rebuild. */
    cell tags=m[map+4],pos=1;
    while (!m[tags+pos]) pos++;
    m[tags+pos]=2;
    m[m[map+3]+pos]=KFC_EMPTY_STRING;
    m[map+2]--;
    memcpy(indexed,m,sizeof indexed);
    compare(map,events,1000,EVENTS,EVENTS,-3);
    assert(m[map+2]==3212 && m[m[map+4]]==8192);
    /* Now use an initially empty map and exercise the exact overflow prefix. */
    map=alloc_block(KFC_RECORD,5,13);
    m[map+1]=alloc_block(KFC_SCALAR,8,0);
    m[map+3]=alloc_block(KFC_REFS,8,0);
    m[map+4]=alloc_block(KFC_SCALAR,8,0);
    for (unsigned i=1;i<=8;i++) m[m[map+3]+i]=KFC_EMPTY_STRING;
    for (unsigned i=0;i<300;i++) m[events+i+1]=objects[i%217];
    memcpy(indexed,m,sizeof indexed);
    compare(map,events,0,300,217,INT64_MAX);
    puts("PASS: dynamic index preserves complete guest layout through collisions, duplicate strings, tombstones, 8192 slots and first overflow.");
}
