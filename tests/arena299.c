/* Runtime oracle. Inputs are allocated once, separately from measured views. */
#include "../seed/kfc_heap.h"
#include <stdio.h>
#include <string.h>
#include <assert.h>

extern int kun25_json(kfc_cell *,kfc_cell *,unsigned);
enum { FIRST=54|(1<<8)|(37<<14), OTHER=54|(2<<8)|(385<<14), ROWS=1024 };
static kfc_cell m[KFC_HEAP_END],snapshot[KFC_HEAP_END];
static unsigned sources[ROWS],policy=KFC_ALLOC;

static void reset(void) {
    memset(m,0,sizeof m);
    m[0]=KFC_FIRST_FRAME;
    m[m[0]]=KFC_FRAME_BASE;
    m[KFC_FRONTIER]=m[KFC_HIGH]=KFC_FIRST_BLOCK;
    m[KFC_STEP]=65536;
}
static unsigned alloc(unsigned n) {
    kfc_cell args[]={n,KFC_SCALAR,0,0};
    assert(kun294_kfc(m,args,policy));
    return (unsigned)args[0];
}
static unsigned text(const char *s) {
    unsigned p=alloc(strlen(s));
    for (unsigned i=0;s[i];i++)m[p+1+i]=(unsigned char)s[i];
    return p;
}
static void root(unsigned slot,unsigned x) {
    m[m[0]+slot]=x;
    m[m[0]+KFC_LOCAL_MASK]|=1ULL<<(slot-1);
}
static unsigned parse(unsigned tag,unsigned src) {
    kfc_cell v[5]={src};
    assert(kun25_json(m,v,tag)==1);
    assert(kfc_live(m,v[0],KFC_RECORD));
    assert(!m[v[0]+1] && m[v[0]+2]==v[0] && !m[v[0]+3]);
    return (unsigned)v[0];
}
static void answer(unsigned doc,unsigned expected) {
    kfc_cell v[5]={doc,0,1,'x',0};
    assert(kun25_json(m,v,51) && v[0]==1);
    v[1]=1;v[0]=doc;
    assert(kun25_json(m,v,53)==1 && !m[doc+1] && m[doc+2]==expected);
}
static void unchanged(unsigned tag,unsigned src) {
    kfc_cell v[5]={src};
    memcpy(snapshot,m,sizeof m);
    assert(!kun25_json(m,v,tag) && v[0]==src && !memcmp(snapshot,m,sizeof m));
}

int main(void) {
    reset();
    for (unsigned i=0;i<ROWS;i++) {
        char s[96];
        snprintf(s,sizeof s,"{\"x\":%u,\"key\":\"\\u9e21-%04u\",\"ok\":true}",i+1000,i);
        sources[i]=text(s);
    }
    unsigned blocks=(unsigned)m[KFC_BLOCKS], cells=(unsigned)m[KFC_CELLS];
    for (unsigned i=0;i<ROWS;i++) {
        unsigned doc=parse(52,sources[i]);
        root(1,doc); answer(doc,i+1000);
    }
    unsigned old_blocks=(unsigned)m[KFC_BLOCKS]-blocks, old_cells=(unsigned)m[KFC_CELLS]-cells;
    blocks=(unsigned)m[KFC_BLOCKS];cells=(unsigned)m[KFC_CELLS];
    unsigned doc=0;
    for (unsigned i=0;i<ROWS;i++) {
        unsigned fresh=parse(FIRST,sources[i]);
        if (i) assert(doc==fresh);
        doc=fresh; root(1,doc); answer(doc,i+1000);
        assert(m[doc+4]==sources[i]);
    }
    assert(old_blocks==ROWS && m[KFC_BLOCKS]==blocks+1);
    printf("PASS: %u complete distinct JSON parses, blocks %u -> %u, incremental bytes %u -> %u.\n",
           ROWS, old_blocks,(unsigned)m[KFC_BLOCKS]-blocks,8*old_cells,8*((unsigned)m[KFC_CELLS]-cells));
    reset();
    policy=KFC_GEN_ALLOC;
    for (unsigned j=0;j<24;j++) {
        char s[96];
        snprintf(s,sizeof s,"{\"x\":%u,\"key\":\"\\u9e21-%04u\",\"ok\":true}",j+1000,j);
        sources[j]=text(s);
    }
    doc=parse(FIRST,sources[23]);root(1,doc);
    /* Re-entry through a different site or an unmarked slot cannot borrow. */
    root(2,doc);
    unsigned nested=parse(OTHER,sources[19]);
    assert(nested!=doc);
    root(2,nested); answer(nested,1019);answer(doc,1023);
    m[m[0]+KFC_LOCAL_MASK]&=~1ULL;
    unsigned next=parse(FIRST,sources[7]);
    assert(next!=doc);
    root(1,next);doc=next;
    unchanged(FIRST,text("{\"x\":12,\"x\":13}"));
    unchanged(FIRST,text("[1,2,]"));
    unchanged(54,sources[0]);
    kfc_cell wide=text("{\"x\":1001,\"a\":[1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21.25]}");
    m[KFC_SINCE_GC]=m[KFC_STEP]-1;
    unchanged(FIRST,(unsigned)wide);
    m[KFC_SINCE_GC]=0;
    next=parse(FIRST,wide);
    assert(next!=doc);root(1,next);answer(next,1001);
    kfc_cell v[4]={next,23};
    assert(kun25_json(m,v,53)==1 && m[next+1]==1);
    unsigned message=(unsigned)m[next+3];
    assert(kfc_string(m,message));
    root(3,message);
    assert(parse(FIRST,sources[17])==next && !m[next+6]);
    answer(next,1017);
    /* Promote, then rewrite the previously old source slot with a young
     * source. Keep only that cross-generation edge alive for the next GC. */
    m[KFC_SINCE_GC]=m[KFC_STEP];
    unsigned younger=text("{\"x\":3179}");
    assert(kfc_live(m,next,KFC_RECORD));
    assert(parse(FIRST,younger)==next);
    m[KFC_SINCE_GC]=m[KFC_STEP];
    alloc(4);
    assert(kfc_live(m,younger,KFC_SCALAR) && kfc_string(m,message));
    answer(next,3179);
    puts("PASS: site isolation, invalid input, growth rollback, retained diagnostics and old-to-young source barrier.");
}
