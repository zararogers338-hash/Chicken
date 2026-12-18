/* The value-only representation is private to proven JSON consumers.
 * A copied record has no heap edges. Cells 1..3 hold the match result,
 * cell 4 contains a site token, a format/width tag and a stable shape id.
 * No operand points into parser scratch or into another owner's input. */
__attribute__((used)) static const char quick_abi[]="KUN2912_QUICK_V1";
__attribute__((used)) static const char retain_abi[]="KUN2912_RETAIN_V1";
enum { Q_HEAD=4, Q_COMPACT=256, Q_LIMIT=256, Q_NUMBERS=12 };
#define Q_MAGIC UINT32_C(0x514d0000)
#define Q_TAG_MASK UINT32_C(0xfffffe00)

static inline bool value_record(const kfc_cell *m,unsigned d) {
    return !m[d-3] && !m[d-2] && m[d]>=Q_HEAD && (m[d+4]&Q_TAG_MASK)==Q_MAGIC;
}
static unsigned value_previous(kfc_cell *m,unsigned token) {
    unsigned slot=(token>>8)&63;
    if (!slot || slot>32 || m[0]<KFC_FIRST_FRAME ||
        !(m[m[0]+KFC_LOCAL_MASK]&(UINT64_C(1)<<(slot-1)))) return 0;
    kfc_cell d=m[m[0]+slot];
    if (!kfc_live(m,d,KFC_RECORD) || !value_record(m,(unsigned)d) ||
        (m[d+4]>>32)!=token) return 0;
    return (unsigned)d;
}

static int store_values(struct kfc_arena *a,kfc_cell *v,unsigned token,
                        const struct shape *shape,const kfc_cell *values) {
    kfc_cell *m=a->m;
    unsigned n=shape->numbers;
    bool packed=!token && n>1;
    if (packed) for (unsigned i=0;i<n;i++) {
        if (values[i]+UINT64_C(2147483648)>UINT32_MAX) { packed=false; break; }
    }
    unsigned size=Q_HEAD+(packed?(n+1)/2:n);
    unsigned doc=token?value_previous(m,token):0;
    bool fresh=!doc || m[doc]<size;
    if (fresh) {
        if (!arena_reserve(a,1,size,token!=0)) return 0;
        doc=kfc_alloc(a,size,KFC_RECORD,0);
    }
    m[doc+1]=0; m[doc+2]=doc; m[doc+3]=0;
    m[doc+4]=((uint64_t)token<<32)|Q_MAGIC|(packed?Q_COMPACT:0)|shape->id;
    if (packed) {
        for (unsigned i=0;i<n;i+=2) {
            uint64_t upper=i+1<n ? values[i+1]<<32 : 0;
            m[doc+Q_HEAD+1+i/2]=upper|(uint32_t)values[i];
        }
    } else {
        for (unsigned i=0;i<n;i++) m[doc+Q_HEAD+1+i]=values[i];
    }
    if (fresh) kfc_publish(a);
    v[0]=doc;
    return 1;
}

static int read_values(kfc_cell *m,kfc_cell *v,unsigned op) {
    unsigned d=(unsigned)v[0],tag=(unsigned)m[d+4],id=tag&255;
    if (!id || id>atomic_load_explicit(&nclasses,memory_order_acquire)) return 0;
    const struct shape *shape=classes+id-1;
    kfc_cell parent=v[1];
    unsigned kind=parent<shape->n ? shape->field[parent].kind : 0;
    if (op==95) {
        /* The generated guard checked both references are the same.
         * Leave the operand stack untouched on every declined lookup. */
        if (kind!=OBJECT || v[2]>16) return 0;
        parent=shape_lookup(shape,m,v,(unsigned)parent,P_LIT);
        if (parent>=shape->n || shape->field[parent].kind!=NUMBER) return 0;
        kind=NUMBER;
        op=P_INTEGER;
    }
    if (op==P_INTEGER || op==P_INT) {
        if (kind!=NUMBER) return op==P_INTEGER ? 2 : 0;
        unsigned k=shape->field[parent].number;
        unsigned i=Q_HEAD+1+((tag&Q_COMPACT) ? k/2 : k);
        if (i>m[d]) return 0;
        kfc_cell value=m[d+i];
        if (tag&Q_COMPACT) {
            uint32_t lo=(uint32_t)(value>>(32*(k&1)));
            value=(lo^UINT32_C(0x80000000))-UINT64_C(0x80000000);
        }
        m[d+1]=0; m[d+2]=value; m[d+3]=0; v[0]=d;
        return 1;
    }
    bool named=op==P_LIT || op==P_GET;
    if (op==P_LIT && v[2]>16) return 0;
    unsigned index=UINT32_MAX;
    if (kind==OBJECT || (!named && kind==ARRAY)) {
        if (op==P_GET && !kfc_string(m,v[2])) return 0;
        index=shape_lookup(shape,m,v,(unsigned)parent,op);
    }
    v[0]=index==UINT32_MAX ? UINT64_MAX : index;
    return 1;
}

/* The syntax plan was created by the full parser after checking duplicates
 * and depth. Match EVERY structural byte again. A dynamic leaf must be a
 * complete valid token ending at the next matched gap. Do not cache values. */
static bool quick_scan(struct scan *s,const struct shape *shape,kfc_cell *values,uint32_t *spans) {
    unsigned pos=0,number_id=0,n=s->length;
    const unsigned char *pattern=shape->syntax,*src=s->source;
    for (unsigned i=0;i<shape->steps;i++) {
        unsigned gap=shape->plan[i].gap;
        if (gap>=n-pos || memcmp(pattern,src+pos,gap)) return false;
        pos+=gap;
        pattern+=gap;
        switch (shape->plan[i].kind) {
        case NUMBER: {
            bool neg=src[pos]=='-';
            pos+=neg;
            if (pos>=n || !digit(src[pos])) return false;
            unsigned start=pos;
            uint64_t x=src[pos++]-'0';
            if (x) {
                while (pos<n && digit(src[pos])) x=x*10+(src[pos++]-'0');
            }
            /* Wider integers, decimals and exponents use the original
             * scanner including its exact error precedence. */
            if (pos-start>18 || (pos<n && (digit(src[pos]) || src[pos]=='.' ||
                                        src[pos]=='e' || src[pos]=='E'))) return false;
            if (spans) spans[number_id]=start-neg+(pos<<16);
            values[number_id++]=neg ? 0-x : x;
            break;
        }
        case STRING:
            s->pos=pos; s->used=0;
            if (!quoted(s)) return false;
            pos=s->pos;
            break;
        case BOOLEAN:
            if (n-pos>=4 && !memcmp(src+pos,"true",4)) pos+=4;
            else if (n-pos>=5 && !memcmp(src+pos,"false",5)) pos+=5;
            else return false;
            break;
        case NIL:
            if (n-pos<4 || memcmp(src+pos,"null",4)) return false;
            pos+=4;
            break;
        default: return false;
        }
    }
    return shape->tail==n-pos && !memcmp(pattern,src+pos,shape->tail);
}

/* Materialize eligible integer leaves when a document can escape. Even
 * on a shape miss, avoid retaining the source across future collections.
 * Numeric diagnostics and unsupported widths keep the canonical layout. */
static int shape_values(struct kfc_arena *a,kfc_cell *v,const struct scan *s,unsigned token,
                        const struct shape *shape,const uint32_t *spans) {
    kfc_cell values[Q_NUMBERS];
    if (s->int_errors || shape->numbers>Q_NUMBERS) return 0;
    for (unsigned i=0;i<shape->numbers;i++) {
        unsigned first=spans[i]&65535,last=spans[i]>>16;
        if (packed_int(s->guest+first,last-first,&values[i])) return 0;
    }
    return store_values(a,v,token,shape,values) ? 1 : -1;
}
