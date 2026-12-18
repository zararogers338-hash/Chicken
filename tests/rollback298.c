#include <stdint.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../seed/kfc_heap.h"
static kfc_cell m[KFC_HEAP_END],snapshot[KFC_HEAP_END];
static kfc_cell alloc(unsigned n,unsigned type){
    kfc_cell v[4]={n,type,0,0};
    if (!kun294_kfc(m,v,KFC_GEN_ALLOC))
        return 0;
    return v[0];
}
int main(){
    m[0]=KFC_FIRST_FRAME;
    m[KFC_FIRST_FRAME]=KFC_FRAME_BASE;
    m[KFC_HIGH]=m[KFC_FRONTIER]=KFC_FIRST_BLOCK;
    m[KFC_STEP]=20000;
    unsigned a=alloc(8194,KFC_REFS);
    assert(a);
    m[m[0]+1]=a;
    m[m[0]+KFC_LOCAL_MASK]=1;
    m[KFC_SINCE_GC]=20000;
    unsigned first=0, last=0;
    for(unsigned i=0;i<8193;i++){
        unsigned x=alloc(1,KFC_SCALAR);
        assert(x);
        if(i==0)first=x;
        if(i==8192)last=x;
        m[x+1]=100000000+i;
        m[a+1+i]=x;
        kfc_barrier(m,a+1+i,x);
    }
    m[KFC_SINCE_GC]=20000;
    memcpy(snapshot,m,sizeof m);
    assert(!alloc(1,KFC_SCALAR));
    assert(!memcmp(snapshot,m,sizeof m));
    assert(m[KFC_CYCLES]==1);
    m[a+1]=0;
    unsigned extra=alloc(4,KFC_SCALAR);
    assert(extra);
    assert(!kfc_live(m,first,KFC_SCALAR));
    assert(kfc_live(m,last,KFC_SCALAR));
    assert(m[KFC_CYCLES]==2);
    for(unsigned i=1;i<8193;i++){
        unsigned p=m[a+1+i];
        assert(kfc_live(m,p,KFC_SCALAR));
        assert(m[p+1]==100000000+i);
    }
    assert(kfc_live(m,a,KFC_REFS));
    assert(m[KFC_BLOCKS]==8194);
    printf("ok count 8193 rejection, 8192 commit, first %llu last %llu\n",(unsigned long long)first,(unsigned long long)last);
}

