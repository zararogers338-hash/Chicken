/* Private read-only JSON view for closed, verified match arms. No native
 * pointer survives a call. The public json_doc representation is untouched.
 *
 * KFC record cells 1..3 are the nonescaping Result<int,string> scratch.
 * Cells 4..7 hold source and immutable diagnostic strings, 8..10 metadata.
 * A short document uses one word per preorder entry; the larger layout
 * keeps two. The decoded UTF-8 pool follows the entire table.
 *
 * The verified match reads the parse tag and payload before it can call
 * a consumer. Use its three cells a second time for the nonescaping int
 * Result. Their initial payload is the record's own address; it is never
 * an edge to a distinct object, so slot 2 is always a scalar to the GC.
 */
__attribute__((used)) static const char kun297_json_capability[]="KUN297_COMPACT_V1";
__attribute__((used)) static const char kun298_json_capability[]="KUN298_SMALL_V1";
enum { P_PARSE=46, P_GET, P_INT, P_AT, P_SIZE, P_LIT, P_BUILD, P_INTEGER, P_HEADER=10, P_MASK=124 };
#define PACKED_MAGIC UINT64_C(0x4b554e3239374a53)
#define SMALL_MAGIC UINT64_C(0x4b554e3239384a53)
enum { E_EXPECT=1, E_INVALID=2, E_RANGE=3 };
static const char *const p_errors[]={"","expected JSON number","invalid integer","integer out of range"};

/* Match string_try_int's error precedence even for exponents, decimals
 * and magnitudes just outside int64. Called only for complete JSON tokens. */
static unsigned packed_int(const kfc_cell *p,unsigned len,kfc_cell *out) {
    bool neg=(*p=='-');
    if (neg) { ++p; --len; }
    while (len && *p=='0') { ++p; --len; }
    if (len>19) return E_RANGE;
    uint64_t v=0,limit=neg ? UINT64_C(1)<<63 : INT64_MAX;
    const char *bound=neg ? "9223372036854775808" : "9223372036854775807";
    bool tied=len==19;
    for (unsigned j=0;j<len;j++) {
        if (p[j]<'0' || p[j]>'9') return E_INVALID;
        if (tied && p[j]>(unsigned char)bound[j]) return E_RANGE;
        tied=tied && p[j]==(unsigned char)bound[j];
        v=v*10+p[j]-'0';
    }
    if (v>limit) return E_RANGE;
    *out=neg ? 0-v : v;
    return 0;
}


/* A per-site KFC arena with one live generation at a time. The high half of
 * cell 10 is a site token, never an address. No native slot table, weak
 * pointers or retained source bytes outside the managed heap. */
__attribute__((used)) static const char kun299_json_capability[]="KUN299_JSON_ARENA_V1";
enum { P_ARENA=54 };
#include "json_shapes.inc"

static bool arena_reserve(struct kfc_arena *a,unsigned blocks,unsigned payload,bool reusable) {
    if (!blocks) return true;
    kfc_cell *m=a->m;
    uint64_t limit=kfc_budget(m,a->young);
    if (m[KFC_HIGH]<m[KFC_FRONTIER] || m[KFC_HIGH]>=KFC_HEAP_END ||
        m[KFC_SINCE_GC]>=limit || blocks>limit-m[KFC_SINCE_GC]) return false;
    if (!a->young && m[KFC_FREE]>KFC_SMALL_SPANS &&
        payload+blocks*KFC_HEADER_CELLS<kfc_limit(m)-a->next) return true;
    if (kfc_reserve(a,blocks,payload)) return true;
    /* A reusable view amortizes the cold bin walk over subsequent parses. */
    return reusable && blocks==1 && payload+KFC_HEADER_CELLS>=kfc_limit(m)-m[KFC_FRONTIER] &&
           kfc_reserve_gap(a,payload);
}

#include "json_values.inc"

static unsigned arena_previous(kfc_cell *m,unsigned token) {
    unsigned slot=(token>>8)&63;
    if (!slot || slot>32 || m[0]<KFC_FIRST_FRAME ||
        !(m[m[0]+KFC_LOCAL_MASK] & (UINT64_C(1)<<(slot-1)))) return 0;
    kfc_cell d=m[m[0]+slot];
    if (!kfc_live(m,d,KFC_RECORD) || m[d]<P_HEADER+1 ||
        m[d-3]!=P_MASK || m[d-2] || (m[d+10]>>32)!=token ||
        (m[d+9]!=PACKED_MAGIC && m[d+9]!=SMALL_MAGIC && m[d+9]!=SHAPE_MAGIC)) return 0;
    return (unsigned)d;
}

static bool same_diagnostic(const kfc_cell *m, kfc_cell q, unsigned k) {
    if (!kfc_string(m,q) || m[q]!=strlen(p_errors[k])) return false;
    for (unsigned j=0;j<m[q];j++)
        if (m[q+1+j]!=(unsigned char)p_errors[k][j]) return false;
    return true;
}

static int compact_build(struct kfc_arena *a,kfc_cell *v,const struct scan *s,bool fused,unsigned token,
                        const struct shape *shape,const uint32_t *spans) {
    kfc_cell *m=a->m, src=v[0];
    unsigned n=s->count;
    if (!n || s->used>4096 || n>2049) return 0;
    /* Each offset, length and skip fits in one byte: first/last are
     * byte offsets, used <= length and count <= length/2+1. */
    bool small=fused && s->length<=UINT8_MAX;
    unsigned words=small ? n : n*2;
    unsigned size=shape ? P_HEADER+((shape->numbers+1u)/2u) : P_HEADER+words+(s->used+7)/8;
    if (size<=P_HEADER) size=P_HEADER+1;
    /* P7 requires a prebuilt "expected JSON number" string. P8 only
     * creates that diagnostic on the canonical error continuation. */
    unsigned errors=s->int_errors | (fused ? 0 : 1u<<E_EXPECT);
    unsigned previous=token ? arena_previous(m,token) : 0;
    bool reuse=previous && m[previous]>=size;
    /* The current frame retains at most one buffer per eligible site. On a
     * growth allocate a replacement; leave the prior generation intact until
     * the complete input and the entire reservation have been validated. */
    unsigned reserve=size;
    if (previous && !reuse) reserve=(size+7)&~7u;
    unsigned blocks=reuse ? 0 : (fused ? 1 : 2);
    unsigned payload=reuse ? 0 : reserve+(fused ? 0 : 3);
    kfc_cell diagnostics[4]={0};
    for (unsigned k=1;k<=3;k++) if (errors&(1u<<k)) {
        /* These strings may already have escaped in an Err arm. Reuse the
         * exact immutable literal, never mutate it or remember user values. */
        if (previous && same_diagnostic(m,m[previous+4+k],k)) {
            diagnostics[k]=m[previous+4+k];
        } else {
            ++blocks;
            payload+=(unsigned)strlen(p_errors[k]);
        }
    }
    if (!arena_reserve(a,blocks,payload,token!=0)) return 0;

    unsigned doc=reuse ? previous : kfc_alloc(a,reserve,KFC_RECORD,P_MASK);
    unsigned result=fused ? doc : kfc_alloc(a,3,KFC_RECORD,6);
    m[result+1]=0; m[result+2]=doc; m[result+3]=0;
    if (!fused) m[doc+1]=m[doc+2]=m[doc+3]=0;
    m[doc+4]=src;
    if (reuse) kfc_barrier(m,doc+4,src);
    for (unsigned k=1;k<=3;k++) {
        if ((errors&(1u<<k)) && !diagnostics[k])
            diagnostics[k]=make_string(a,(const unsigned char *)p_errors[k],(unsigned)strlen(p_errors[k]));
        m[doc+4+k]=diagnostics[k];
        if (reuse && diagnostics[k]) kfc_barrier(m,doc+4+k,diagnostics[k]);
    }
    m[doc+8]=n; m[doc+9]=small ? SMALL_MAGIC : PACKED_MAGIC;
    m[doc+10]=((uint64_t)token<<32)|s->used;
    kfc_cell *table=m+doc+P_HEADER+1;
    if (shape) {
        m[doc+9]=SHAPE_MAGIC;
        m[doc+10]=((uint64_t)token<<32)|shape->id;
        m[doc+size]=0;
        memcpy(table,spans,shape->numbers*sizeof(*spans));
    } else if (small) {
        for (unsigned i=0;i<n;i++) {
            const struct node *x=s->nodes+i;
            table[i]=x->first | ((uint64_t)x->last<<8) | ((uint64_t)x->next<<16)
                | ((uint64_t)x->kind<<24) | ((uint64_t)x->name<<32)
                | ((uint64_t)x->key_length<<40) | ((uint64_t)x->value_length<<48);
        }
    } else for (unsigned i=0;i<n;i++) {
        const struct node *x=s->nodes+i;
        table[2*i]=x->first|((uint64_t)x->last<<16)|((uint64_t)x->next<<32)|((uint64_t)x->kind<<48);
        table[2*i+1]=x->name|((uint64_t)x->key_length<<16)|((uint64_t)x->value_length<<32);
    }
    if (!shape && s->used) {
        m[doc+size]=0; /* zero pad the final partial word */
        memcpy(table+words,s->text,s->used);
    }
    if (blocks) kfc_publish(a);
    v[0]=result;
    return 1;
}

/* Keep the cold node array, hash table and decoder off the hot stack.
 * Limit quick scans to short inputs; longer or ambiguous inputs continue
 * in compact_parse. Every byte is still narrowed and range-checked. */
static int quick_parse(struct kfc_arena *a,kfc_cell *v,unsigned token,unsigned flags,
                       const unsigned char *bytes,unsigned n,unsigned hint) {
    unsigned id=atomic_load_explicit(&predictions[hint],memory_order_acquire);
    if (!id) return 0;
    const struct shape *shape=classes+id-1;
    if (shape->numbers>Q_NUMBERS || shape->steps>16) return 0;
    unsigned char scratch[Q_LIMIT];
    struct scan s={.source=bytes,.length=n,.text=scratch,.vector=(flags&2)!=0};
    kfc_cell values[Q_NUMBERS];
    if (!token && !(flags&8)) {
        uint32_t spans[Q_NUMBERS];
        if (!quick_scan(&s,shape,values,spans)) return 0;
        s.count=shape->n;
        return compact_build(a,v,&s,true,0,shape,spans) ? 1 : -1;
    }
    if (!quick_scan(&s,shape,values,NULL)) return 0;
    return store_values(a,v,token,shape,values) ? 1 : -1;
}

static int pack_shape(struct kfc_arena *a,kfc_cell *v,struct scan *s,bool fused,unsigned token,
                      unsigned flags,const struct shape *shape,const uint32_t *spans) {
    if (shape && (token ? (flags&4) && s->length<=Q_LIMIT : (flags&8)!=0)) {
        int result=shape_values(a,v,s,token,shape,spans);
        if (result) return result==1;
    }
    return compact_build(a,v,s,fused,token,shape,spans);
}

__attribute__((noinline)) static int scan_document(struct kfc_arena *a,kfc_cell *v,bool fused,
        unsigned token,unsigned flags,const unsigned char *bytes,unsigned n,unsigned hint) {
    kfc_cell src=v[0],*m=a->m;
    unsigned limit=n/2+1;
    unsigned char decoded[4096];
    struct node nodes[2049];
    unsigned short slots[4098];
    struct scan scan={.source=bytes,.length=n,.limit=limit,.nodes=nodes,
                      .slots=slots,.text=decoded,.guest=m+src+1,.vector=(flags&2)!=0};
    uint32_t spans[CLASS_NODES];
    if (flags&1) {
        unsigned id=atomic_load_explicit(&predictions[hint],memory_order_acquire);
        if (id) {
            const struct shape *shape=classes+id-1;
            if (shape_scan(&scan,shape,spans))
                return pack_shape(a,v,&scan,fused,token,flags,shape,spans);
            scan.pos=scan.used=scan.int_errors=scan.count=0;
        }
    }
    memset(slots,0,2*limit*sizeof *slots);
    space(&scan);
    if (!parse_value(&scan,0,0,0)) return 0;
    space(&scan);
    if (scan.pos!=n) return 0;
    const struct shape *shape=(flags&1) ? shape_intern(&scan,spans) : NULL;
    if (shape) atomic_store_explicit(&predictions[hint],shape->id,memory_order_release);
    return pack_shape(a,v,&scan,fused,token,flags,shape,spans);
}

static int compact_parse(struct kfc_arena *a,kfc_cell *v,bool fused,unsigned token,unsigned flags) {
    kfc_cell src=v[0],*m=a->m;
    if (!kfc_string(m,src) || !m[src] || m[src]>4096) return 0;
    unsigned n=(unsigned)m[src],hint=0;
    unsigned char bytes[4096];
    if (!narrow(bytes,m+src+1,n)) return 0;
    if (flags&1) {
        struct scan view={.source=bytes,.length=n,.vector=(flags&2)!=0};
        hint=shape_hint(&view);
        if ((flags&4) && n<=Q_LIMIT) {
            int found=quick_parse(a,v,token,flags,bytes,n,hint);
            if (found) return found==1;
        }
    }
    return scan_document(a,v,fused,token,flags,bytes,n,hint);
}

static inline bool compact_doc(const kfc_cell *m,kfc_cell d) {
    return m && m[KFC_FRONTIER]<=KFC_HEAP_END && kfc_live(m,d,KFC_RECORD) &&
           (value_record(m,(unsigned)d) || (m[d]>=P_HEADER+1 && m[d-3]==P_MASK &&
           (m[d+9]==PACKED_MAGIC || m[d+9]==SMALL_MAGIC || m[d+9]==SHAPE_MAGIC)));
}

/* Consumers never allocate directly. Return 2 only for the new P_INTEGER
 * continuation, with the original stack and heap unchanged. */
static int compact_use(kfc_cell *m,kfc_cell *v,unsigned op) {
    kfc_cell d=v[0],parent=v[1];
    if (!m[d-3]) return read_values(m,v,op);
    bool small=m[d+9]==SMALL_MAGIC;
    unsigned stride=small ? 1 : 2;
    unsigned token=(unsigned)(m[d+10]>>32), used=(unsigned)m[d+10];
    if (!m[d+8] || m[d+8]>(small ? 128u : 2049u) || used>(small ? 255u : 4096u) ||
        (token && (token&255)!=P_ARENA)) return 0;
    unsigned n=(unsigned)m[d+8], size=P_HEADER+stride*n+(used+7)/8;
    const kfc_cell *table=m+d+P_HEADER+1;
    uint64_t meta=0;
    unsigned kind=0;
    if (m[d+9]==SHAPE_MAGIC) {
        if (!used || used>atomic_load_explicit(&nclasses,memory_order_acquire)) return 0;
        const struct shape *shape=classes+used-1;
        size=P_HEADER+(shape->numbers ? (shape->numbers+1u)/2u : 1u);
        if (shape->n!=n || size>m[d] || (!token && size!=m[d])) return 0;
        if (parent<n) {
            const struct shape_field *field=shape->field+parent;
            kind=field->kind;
            if (kind==NUMBER)
                meta=table[field->number>>1]>>(32*(field->number&1));
        }
        if (op!=P_INT && op!=P_INTEGER) {
            bool named=op==P_LIT || op==P_GET;
            if (op==P_LIT && v[2]>16) return 0;
            unsigned id=UINT32_MAX;
            if (kind==OBJECT || (!named && kind==ARRAY)) {
                if (op==P_GET && !kfc_string(m,v[2])) return 0;
                id=shape_lookup(shape,m,v,(unsigned)parent,op);
            }
            v[0]=id==UINT32_MAX ? UINT64_MAX : id;
            return 1;
        }
    } else {
        if (size>m[d] || (!token && size!=m[d])) return 0;
        meta=parent<n ? table[stride*parent] : 0;
        kind=small ? (meta>>24)&255 : meta>>48;
    }
    if (op==P_INT || op==P_INTEGER) {
        unsigned why=E_EXPECT;
        kfc_cell number=0;
        if (kind==NUMBER) {
            unsigned pos=small ? meta&255 : meta&65535;
            unsigned end=small ? (meta>>8)&255 : (meta>>16)&65535;
            kfc_cell src=m[d+4];
            if (!kfc_string(m,src) || pos>=end || end>m[src]) return 0;
            why=packed_int(m+src+pos+1,end-pos,&number);
        }
        /* The compiler feeds -1 to the canonical json_int error arm.
         * Its first condition excludes any access to private fields. */
        if (why==E_EXPECT && op==P_INTEGER) return 2;
        if (why && !kfc_string(m,m[d+4+why])) return 0;
        m[d+1]=why!=0;
        m[d+2]=number;
        m[d+3]=why ? m[d+4+why] : 0;
        if (why) kfc_barrier(m,d+3,m[d+3]);
        v[0]=d;
        return 1;
    }
    const unsigned char *pool=(const unsigned char *)(table+n*stride);
    kfc_cell answer=UINT64_MAX;
    bool named=op==P_LIT || op==P_GET;
    if (op==P_LIT && v[2]>16) return 0;
    if (kind==OBJECT || (!named && kind==ARRAY)) {
        unsigned end=small ? (meta>>16)&255 : (meta>>32)&65535;
        unsigned j=(unsigned)parent+1, count=0;
        if (end<j || end>n) return 0;
        if (op==P_GET && !kfc_string(m,v[2])) return 0;
        while (j<end) {
            if (named) {
                uint64_t fields=small ? table[j]>>32 : table[2*j+1];
                unsigned off=small ? fields&255 : fields&65535;
                unsigned len=small ? (fields>>8)&255 : (fields>>16)&65535;
                if (off>used || len>used-off) return 0;
                kfc_cell key=v[2];
                if (op==P_LIT) {
                    if (len==key && !memcmp(pool+off,v+3,len)) { answer=j; break; }
                } else if (len==m[key]) {
                    unsigned k=0;
                    while (k<len && m[key+k+1]==pool[off+k]) ++k;
                    if (k==len) { answer=j; break; }
                }
            } else if (op==P_AT && count==v[2]) { answer=j; break; }
            unsigned next=small ? (table[j]>>16)&255 : (table[2*j]>>32)&65535;
            if (next<=j || next>end) return 0;
            j=next;
            ++count;
        }
        if (op==P_SIZE) answer=count;
    }
    v[0]=answer;
    return 1;
}
