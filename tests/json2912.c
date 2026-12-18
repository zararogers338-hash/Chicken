/* Compile with seed/kfc_heap.c. The real scanner and layouts are examined
 * directly without touching Kun's public heap counters. */
#include "../seed/json24.c"
#include <stdio.h>
#include <assert.h>
static kfc_cell m[KFC_HEAP_END],snapshot[KFC_HEAP_END];
static unsigned input(const char *text) {
    kfc_cell v[4]={strlen(text),KFC_SCALAR,0,0};
    assert(kun294_kfc(m,v,KFC_ALLOC));
    unsigned p=v[0];
    for (unsigned i=0;text[i];i++) m[p+1+i]=(unsigned char)text[i];
    return p;
}
static unsigned parse(unsigned p,unsigned op) {
    kfc_cell v[]={p};
    assert(kun25_json(m,v,op==99?57:op)==1);
    assert(compact_doc(m,v[0]) && m[v[0]+2]==v[0]);
    return v[0];
}
static int64_t integer(unsigned d,unsigned i) {
    kfc_cell v[]={d,i};
    assert(kun25_json(m,v,53)==1 && !m[d+1]);
    return (int64_t)m[d+2];
}
static void invalid(const char *s) {
    unsigned p=input(s);
    for (unsigned op=99;op<=111;op+=4) {
        kfc_cell v[]={p};
        memcpy(snapshot,m,sizeof m);
        assert(!kun25_json(m,v,op==99?57:op) && v[0]==p);
        assert(!memcmp(snapshot,m,sizeof m));
    }
}
int main(void) {
    m[0]=KFC_FIRST_FRAME;
    m[m[0]]=KFC_FRAME_BASE;
    m[KFC_FRONTIER]=m[KFC_HIGH]=KFC_FIRST_BLOCK;
    m[KFC_STEP]=100000;
    unsigned src=input("{\"x\":-2147483648,\"y\":[2147483647,true,\"0123456789abcdef0123456789abcdef\"]}");
    unsigned old=parse(src,57);
    unsigned d=parse(src,111);
    assert(m[old+4]==src && m[old-3]==P_MASK && m[d-3]==0 && m[d]==5);
    assert(integer(d,1)==INT32_MIN && integer(d,3)==INT32_MAX);
    assert(integer(old,1)==INT32_MIN && integer(old,3)==INT32_MAX);
    unsigned old_bytes=(unsigned)(m[old]+KFC_HEADER_CELLS)*8u;
    unsigned new_bytes=(unsigned)(m[d]+KFC_HEADER_CELLS)*8u;
    unsigned source_bytes=(unsigned)m[src-5]*8u;
    m[d-1]=1; /* Whole-heap sweep with exactly one surviving root. */
    kfc_cell arg=0;
    assert(kun294_kfc(m,&arg,KFC_SWEEP));
    assert(m[KFC_BLOCKS]==1 && !kfc_live(m,src,KFC_SCALAR));
    assert(integer(d,1)==INT32_MIN && integer(d,3)==INT32_MAX);
    printf("PASS: independent retained record %u -> %u bytes, source block %u bytes reclaimed, signed 32-bit bounds.\n",
           old_bytes,new_bytes,source_bytes);
    for (unsigned op=99;op<=111;op+=4) {
        unsigned p=input("{\"x\":-9223372036854775808,\"y\":[9223372036854775807,false,\"q\"]}");
        unsigned e=parse(p,op);
        assert(value_record(m,e)==((op&8)!=0));
        assert(integer(e,1)==INT64_MIN && integer(e,3)==INT64_MAX);
        e=parse(input("{\"x\":1.5,\"y\":[0,true,\"q\"]}"),op);
        kfc_cell v[]={e,1};
        assert(kun25_json(m,v,53)==1 && m[e+1] && kfc_string(m,m[e+3]));
    }
    unsigned tag=127|(1<<8)|(481<<14);
    unsigned first=0;
    for (unsigned i=0;i<1000;i++) {
        char row[112];
        snprintf(row,sizeof row,"{\"x\":%u,\"y\":[-%u,%s,\"v\"]}",i,i+13,i%2?"true":"false");
        unsigned e=parse(input(row),tag);
        assert(value_record(m,e) && (!i || e==first));
        if (!i) first=e;
        m[m[0]+1]=e;
        m[m[0]+KFC_LOCAL_MASK]=1;
        kfc_cell key[5]={e,0,1,'x'};
        assert(kun25_json(m,key,95)==1 && m[e+2]==i);
        assert(integer(e,3)==-(int64_t)(i+13));
    }
    invalid("{\"x\":00,\"y\":[0,true,\"q\"]}");
    invalid("{\"x\":0,\"y\":[0,true,\"q\"]}..");
    invalid("{\"x\":1,\"y\":[-0,true,\"\\ud800\"]}");
    invalid("{\"x\":1,\"\\u0078\":2}");
    invalid("{\"x\":- ,\"y\":[-2,true,\"q\"]}");
    assert(integer(d,1)==INT32_MIN && integer(d,3)==INT32_MAX);
    printf("PASS: 1,000 verified distinct inputs, one %llu-byte arena record, diagnostic fallback and atomic rejection.\n",
           (unsigned long long)(m[first]+KFC_HEADER_CELLS)*8);
}
