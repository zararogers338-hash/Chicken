/* Isolate P7 vs P8 allocation and validate the private dispatch contract. */
#include "../seed/kfc_heap.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

extern int kun25_json(kfc_cell *,kfc_cell *,unsigned);
static kfc_cell m[KFC_HEAP_END], initial[KFC_HEAP_END];

static unsigned setup(const char *source) {
    memset(m,0,sizeof m);
    m[0]=KFC_FIRST_FRAME;
    m[m[0]]=KFC_FRAME_BASE;
    m[KFC_FRONTIER]=m[KFC_HIGH]=KFC_FIRST_BLOCK;
    struct kfc_arena a;
    assert(kfc_open(&a,m));
    unsigned n=(unsigned)strlen(source), src=kfc_alloc(&a,n,KFC_SCALAR,0);
    for (unsigned i=0;i<n;i++) m[src+1+i]=(unsigned char)source[i];
    kfc_publish(&a);
    m[KFC_ROOTS]=1;
    m[KFC_ROOT_BASE]=src;
    memcpy(initial,m,sizeof m);
    return src;
}

static void compare(const char *name,const char *source) {
    unsigned src=setup(source),n=strlen(source);
    unsigned blocks[2], bytes[2], nodes[2];
    for(unsigned j=0;j<2;j++) {
        memcpy(m,initial,sizeof m);
        kfc_cell v[6]={src};
        assert(kun25_json(m,v,j?52:46)==1);
        unsigned result=v[0], doc=m[result+2];
        assert(kfc_live(m,result,KFC_RECORD) && !m[result+1] && kfc_live(m,doc,KFC_RECORD));
        assert((result==doc)==j && m[doc-3]==124 && m[doc+4]==src);
        nodes[j]=(unsigned)m[doc+8];
        unsigned stride=j && n<=255 ? 1 : 2;
        assert(m[doc]==10+nodes[j]*stride+(m[doc+10]+7)/8);
        blocks[j]=(unsigned)(m[KFC_BLOCKS]-initial[KFC_BLOCKS]);
        bytes[j]=(unsigned)(m[KFC_CELLS]-initial[KFC_CELLS])*sizeof(kfc_cell);
        v[0]=doc;v[1]=0;v[2]=5;
        memcpy(v+3,"value",5);
        assert(kun25_json(m,v,51)==1 && v[0]<nodes[j]);
        unsigned id=v[0];
        v[1]=id;v[0]=doc;
        assert(kun25_json(m,v,j?53:48)==1 && v[0]==doc && !m[doc+1] && m[doc+2]==42);
        v[0]=doc;v[1]=UINT64_MAX;
        if (j) {
            kfc_cell snapshot[13];
            memcpy(snapshot,m+doc-2,sizeof snapshot);
            assert(kun25_json(m,v,53)==2);
            assert(!memcmp(snapshot,m+doc-2,sizeof snapshot));
            assert(v[0]==doc && v[1]==UINT64_MAX);
            v[1]=0; /* object instead of number */
            assert(kun25_json(m,v,53)==2 && v[1]==0);
            v[1]=id;
            assert(kun25_json(m,v,53)==1 && m[doc+2]==42);
        } else {
            assert(kun25_json(m,v,48)==1 && m[v[0]+1]==1 && kfc_string(m,m[v[0]+3]));
        }
        assert(m[KFC_BLOCKS]==initial[KFC_BLOCKS]+blocks[j]);
    }
    assert(nodes[0]==nodes[1] && blocks[1]+2==blocks[0] && bytes[1]<bytes[0]);
    printf("%s %u %u %u %u %u %u\n",name,n,nodes[0],blocks[0],blocks[1],bytes[0],bytes[1]);

    /* A one-block document fits even with a single allocation left. */
    for (unsigned slots=0;slots<=blocks[1];++slots) {
        memcpy(m,initial,sizeof m);
        m[KFC_SINCE_GC]=KFC_DEFAULT_STEP-slots;
        kfc_cell v[]={src};
        int rc=kun25_json(m,v,52);
        assert((rc!=0)==(slots==blocks[1]));
        if (!rc) {
            m[KFC_SINCE_GC]=initial[KFC_SINCE_GC];
            assert(v[0]==src && !memcmp(m,initial,sizeof m));
        }
    }
}

int main(void) {
    const char *short_doc="{\"name\":\"bird\",\"value\":42}";
    compare("short",short_doc);
    compare("nested","{\"rows\":[{\"label\":\"\\u9e21\",\"n\":-9},{\"s\":\"\\ud83d\\udc14\",\"q\":[true,null,1.25]}],\"value\":42}");
    compare("wide","{\"a\":1,\"b\":2,\"c\":3,\"d\":4,\"e\":5,\"f\":6,\"g\":7,\"h\":8,\"i\":9,\"j\":10,\"k\":11,\"l\":12,\"m\":13,\"n\":14,\"o\":15,\"p\":16,\"q\":17,\"r\":18,\"s\":19,\"t\":20,\"u\":21,\"v\":22,\"w\":23,\"value\":42}");
    char sample[260];
    for (unsigned n=255;n<=256;++n) {
        memset(sample,' ',n);
        strcpy(sample+n-strlen(short_doc),short_doc);
        compare(n==255?"bound255":"bound256",sample);
    }
    const char *bad[]={"{\"a\":1,\"\\u0061\":2}","[1,]","{}[]","[\"\\udc00\"]","[\"\xc0\x80\"]"};
    for (unsigned i=0;i<sizeof bad/sizeof *bad;i++) {
        unsigned src=setup(bad[i]);
        kfc_cell v[]={src};
        assert(!kun25_json(m,v,52) && v[0]==src && !memcmp(m,initial,sizeof m));
    }
}

