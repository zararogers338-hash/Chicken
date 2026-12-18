/* Direct, deterministic object accounting. Build with seed/kfc_heap.c only. */
#define KUN2911_TEST 1
#include "../seed/json24.c"
#include <assert.h>
#include <stdio.h>

static kfc_cell heap[KFC_HEAP_END],copy[KFC_HEAP_END];
static unsigned source(const char *s) {
    kfc_cell v[4]={strlen(s),KFC_SCALAR,0,0};
    assert(kun294_kfc(heap,v,KFC_ALLOC));
    for (unsigned i=0;i<strlen(s);i++) heap[v[0]+1+i]=(unsigned char)s[i];
    return v[0];
}
static unsigned parse_doc(unsigned input,unsigned op) {
    kfc_cell v[]={input};
    assert(kun25_json(heap,v,op)==1);
    assert(compact_doc(heap,v[0]) && heap[v[0]+2]==v[0]);
    return v[0];
}
static unsigned cls(unsigned d) {
    assert(heap[d+9]==SHAPE_MAGIC);
    return (unsigned)heap[d+10];
}
static kfc_cell query(unsigned d,unsigned parent,const char *key) {
    kfc_cell v[5]={d,parent,strlen(key),0,0};
    memcpy(v+3,key,strlen(key));
    assert(kun25_json(heap,v,P_LIT)==1);
    return v[0];
}
static int64_t number_at(unsigned d,unsigned id) {
    kfc_cell v[]={d,id};
    assert(kun25_json(heap,v,P_INTEGER)==1 && v[0]==d && !heap[d+1]);
    return (int64_t)heap[d+2];
}
static void bad(const char *s) {
    unsigned src=source(s);
    for (unsigned tag=55;tag<=57;tag++) {
        kfc_cell v[]={src};
        memcpy(copy,heap,sizeof heap);
        assert(!kun25_json(heap,v,tag) && v[0]==src && !memcmp(heap,copy,sizeof heap));
    }
}
int main(void) {
    heap[0]=KFC_FIRST_FRAME;
    heap[heap[0]]=KFC_FRAME_BASE;
    heap[KFC_FRONTIER]=heap[KFC_HIGH]=KFC_FIRST_BLOCK;
    heap[KFC_STEP]=100000;
    const char *a="{\"name\":\"ABCDEFGHIJKLMNOPQRSTUVWXYZ\",\"n\":123456789012345678,\"ok\":true,\"sub\":[null,{\"x\":-12}]}";
    unsigned x=source(a);
    unsigned old=parse_doc(x,52);
    unsigned vec=parse_doc(x,56);
    assert(heap[old+9]==SMALL_MAGIC && heap[vec+9]==SMALL_MAGIC);
    assert(vector_digits>=16 && vector_ascii>=16);
    unsigned d=parse_doc(x,57);
    unsigned e=parse_doc(source("{\"name\":\"新\\u9e21\",\"n\":23,\"ok\":false,\"sub\":[null,{\"x\":4510}]}"),57);
    unsigned f=parse_doc(source(" { \"name\":\"\", \"\\u006e\":-5,\"ok\":true,\"sub\":[null,{\"x\":2}] }"),55);
    assert(d!=e && cls(d)==cls(e) && cls(d)==cls(f) && nclasses==1);
    assert(heap[d]<heap[old]);
    assert(number_at(d,query(d,0,"n"))==123456789012345678LL);
    assert(number_at(e,query(e,0,"n"))==23 && number_at(f,query(f,0,"n"))==-5);
    assert(number_at(d,query(d,6,"x"))==-12 && number_at(e,query(e,6,"x"))==4510);
    assert(query(e,0,"missing")==UINT64_MAX);
    unsigned g=parse_doc(source("{\"n\":4,\"name\":\"Z\",\"ok\":true,\"sub\":[null,{\"x\":-1}]}"),57);
    assert(cls(d)!=cls(g) && query(g,0,"n")==1);
    unsigned h=parse_doc(source("{\"name\":\"new\",\"n\":null,\"ok\":true,\"sub\":[null,{\"x\":5}]}"),57);
    assert(cls(d)!=cls(h));
    unsigned error=parse_doc(source("{\"name\":\"A\",\"n\":1e3,\"ok\":true,\"sub\":[null,{\"x\":2}]}"),57);
    kfc_cell q[]={error,query(error,0,"n")};
    assert(cls(error)==cls(d) && kun25_json(heap,q,53) && heap[error+1]);
    assert(kfc_string(heap,heap[error+3]));
    unsigned empty=parse_doc(source("{\"\":7,\"\\u0000\":43}"),57);
    assert(number_at(empty,query(empty,0,""))==7);
    kfc_cell nul=source("a");
    heap[nul+1]=0;
    kfc_cell lookup[]={empty,0,nul};
    assert(kun25_json(heap,lookup,P_GET) && number_at(empty,lookup[0])==43);
    printf("PASS: equivalent decoded names, independent number spans and retained nested data. KFC bytes %llu -> %llu, registry %zu bytes.\n",
            (unsigned long long)(heap[old]+6)*8,(unsigned long long)(heap[d]+6)*8,
            sizeof classes+sizeof predictions+sizeof nclasses+sizeof publishing);
    bad("{\"name\":\"A\",\"n\":01,\"ok\":true,\"sub\":[null,{\"x\":7}]}");
    bad("{\"name\":\"A\",\"n\":3,\"ok\":true,\"sub\":[null,{\"x\":7}]}x");
    bad("{\"name\":\"\\ud800\",\"n\":3,\"ok\":true,\"sub\":[null,{\"x\":7}]}");
    bad("{\"name\":\"A\",\"n\":3,\"\\u006e\":7}");
    bad("{\"name\":\"A\",\"n\":1e,\"ok\":true,\"sub\":[null,{\"x\":7}]}");
    bad("{\"name\":\"A\",\"n\":3,\"ok\":false,\"sub\":[null,{\"x\":7,}]}");
    bad("{\"name\":\"\\u00!f\",\"n\":3}");
    bad("{\"name\":\"\xc0\x80\"}");
    /* Boundaries across the SIMD block and physical document size. */
    for (unsigned len=0;len<350;len++) {
        char row[480];
        int head=snprintf(row,sizeof row,"{\"x\":%u,\"b\":\"",len);
        memset(row+head,'a',len);
        strcpy(row+head+len,"\\n\\u9e21\"}");
        unsigned src=source(row);
        for (unsigned op=52;op<=57;op++) if (op!=53 && op!=54) {
            unsigned doc=parse_doc(src,op);
            assert(number_at(doc,query(doc,0,"x"))==len);
        }
    }
    for (unsigned i=0;i<CLASS_LIMIT+1;i++) {
        char row[64];
        snprintf(row,sizeof row,"{\"extra%u\":%u}",i,i);
        unsigned doc=parse_doc(source(row),57);
        assert(number_at(doc,1)==i);
        if (i==CLASS_LIMIT) assert(heap[doc+9]==SMALL_MAGIC);
    }
    assert(nclasses==CLASS_LIMIT && cls(parse_doc(x,57))==cls(d));
    assert(number_at(d,query(d,0,"n"))==123456789012345678LL);
    printf("PASS: 350 length boundaries in four modes, invalid input rollback, bounded registry, %lu digit and %lu ASCII lanes.\n",
            vector_digits,vector_ascii);
}
