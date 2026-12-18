/* Differential oracle. Run the exact P10 and P12 providers, comparing
 * all guest bytes and every published prefix, including on failure. */
#include <assert.h>
#include <stdio.h>
#include "../seed/collection24.c"
static cell a[KFC_HEAP_END],b[KFC_HEAP_END],keys[4400];
static cell make(unsigned kind,unsigned n,unsigned mask) {
    cell args[4]={n,kind,mask,0};
    assert(kun294_kfc(a,args,KFC_ALLOC));
    return args[0];
}
static cell newmap(void) {
    cell m=make(KFC_RECORD,5,13);
    a[m+1]=make(KFC_SCALAR,8,0);
    a[m+3]=make(KFC_REFS,8,0);
    a[m+4]=make(KFC_SCALAR,8,0);
    for(unsigned i=1;i<=8;++i) a[a[m+3]+i]=KFC_EMPTY_STRING;
    return m;
}
static void diff(cell map,cell src,unsigned n,unsigned op,cell rhs,unsigned stop) {
    cell left[12]={map,src,17,rhs,0,n,1,0,0,op,1,0},right[12];
    memcpy(right,left,sizeof right);
    memcpy(b,a,sizeof b);
    int old=kun24_collection(a,left,MAP_INDEX_BATCH);
    int current=kun24_collection(b,right,MAP_ADAPT_BATCH);
    assert(old==current && left[4]==stop);
    assert(!memcmp(left,right,sizeof left) && !memcmp(a,b,sizeof a));
}
int main(void) {
    a[0]=KFC_FIRST_FRAME;
    a[a[0]]=KFC_FRAME_BASE;
    a[KFC_HIGH]=a[KFC_FRONTIER]=KFC_FIRST_BLOCK;
    a[KFC_STEP]=60000;
    for (unsigned i=0;i<4400;i++) {
        cell p=keys[i]=make(KFC_SCALAR,5,0);
        unsigned x=i%4159;
        a[p+1]='k'; a[p+2]=0; a[p+3]=x>>8; a[p+4]=x&255;
        a[p+5]=(255-a[p+3]-a[p+4])&255;
    }
    cell src=make(KFC_REFS,13000,0);
    for(unsigned i=0;i<13000;i++) a[src+1+i]=keys[(i*971)%4400];
    a[src+2]=KFC_EMPTY_STRING;
    cell m=newmap();
    diff(m,src,13000,MAP_IADD,13,13000);
    assert(a[m+2]==4160 && a[a[m+4]]==8192);
    /* Repeat on a small, collision-heavy set. Invalid inputs terminate
     * at exactly the first unavailable key, including an empty prefix. */
    for(unsigned i=0;i<13000;i++) a[src+1+i]=keys[(i*19)%511];
    m=newmap();
    for(unsigned op=MAP_IADD;op<=MAP_XOR;op++) diff(m,src,13000,op,1,13000);
    for(unsigned i=1;i<=3;i++) {
        unsigned slot=i*17;
        cell old=a[src+slot];
        a[src+slot]=0;
        diff(m,src,13000,MAP_IADD,11,slot-1);
        a[src+slot]=old;
    }
    cell tags=a[m+4];
    unsigned hole=1;
    while (!a[tags+hole]) ++hole;
    a[tags+hole]=2; a[a[m+3]+hole]=KFC_EMPTY_STRING; a[m+2]--;
    diff(m,src,13000,MAP_ISUB,1,13000);
    for(unsigned i=0;i<13000;i++) a[src+1+i]=keys[i%199];
    diff(newmap(),src,13000,MAP_IADD,INT64_MAX-17,199);
    diff(newmap(),src,13000,MAP_ISUB,INT64_MAX,199);
    /* A stale pair of valid-looking slot numbers must not create a hit. */
    m=newmap();
    diff(m,src,2048,MAP_IADD,1,2048);
    atomic_store_explicit(&buckets[hint_id(m,keys[431])],0x9fff8001u,memory_order_relaxed);
    cell v[3]={m,keys[431],999};
    assert(kun24_collection(a,v,MAP_GET) && v[0]==999);
    puts("PASS: ordered P10/P12 heap parity, 8192-slot transition, 7 operations, deletes, stale hints and exact error prefixes.");
}
