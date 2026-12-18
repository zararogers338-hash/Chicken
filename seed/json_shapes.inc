/* Immutable, process-local hidden classes. Identifiers are stable even
 * after an arena is reused or the collector moves an unrelated document.
 * No caller, VM or guest address is retained. Never recycle a published id.
 * An exhausted registry falls back to ordinary compact documents. */
#include <stdatomic.h>
__attribute__((used)) static const char shape_abi[]="KUN2911_SHAPES_V1";
#define SHAPE_MAGIC UINT64_C(0x4b554e323931314a)
enum { CLASS_LIMIT=64, CLASS_NODES=48, CLASS_KEYS=256, CLASS_PLAN=384 };
struct shape_field {
    unsigned char parent, kind, next, count;
    unsigned char key, length, number;
};
struct shape_step {
    unsigned char kind;
    unsigned short gap;
};
struct shape {
    uint32_t fingerprint;
    unsigned char id,n,steps,numbers;
    unsigned short tail;
    struct shape_field field[CLASS_NODES];
    unsigned char names[CLASS_KEYS], slots[128];
    /* Only syntax and property names. Dynamic leaves are always rescanned. */
    unsigned char syntax[CLASS_PLAN];
    struct shape_step plan[CLASS_NODES];
};
static struct shape classes[CLASS_LIMIT];
static _Atomic unsigned nclasses;
static _Atomic unsigned char predictions[2048];
static atomic_flag publishing=ATOMIC_FLAG_INIT;

static unsigned key_bucket(unsigned parent,unsigned length,unsigned first,unsigned last) {
    return ((parent*71u+first*13u+last*37u+length*29u)*2654435761u)>>25;
}
static unsigned shape_lookup(const struct shape *shape,const kfc_cell *m,const kfc_cell *v,
                             unsigned parent,unsigned op) {
    const struct shape_field *field=shape->field+parent;
    if (op==P_SIZE) return field->count;
    if (op==P_AT) {
        if (v[2]>=field->count) return UINT32_MAX;
        unsigned child=parent+1;
        for (unsigned i=0;i<v[2];i++) child=shape->field[child].next;
        return child;
    }
    const unsigned char *bytes=(const unsigned char *)(v+3);
    const kfc_cell *cells=op==P_GET ? m+v[2]+1 : NULL;
    unsigned length=(unsigned)(cells ? m[v[2]] : v[2]);
    if (length>255) return UINT32_MAX;
    unsigned first=length ? (cells ? (unsigned)cells[0] : bytes[0]) : 0;
    unsigned last=length ? (cells ? (unsigned)cells[length-1] : bytes[length-1]) : 0;
    unsigned slot=key_bucket(parent,length,first,last);
    while (shape->slots[slot]) {
        unsigned j=shape->slots[slot];
        const struct shape_field *x=shape->field+j;
        if (x->parent==parent && x->length==length) {
            const unsigned char *key=shape->names+x->key;
            if (!cells) {
                if (!memcmp(key,bytes,length)) return j;
            } else {
                unsigned k=0;
                while (k<length && cells[k]==key[k]) ++k;
                if (k==length) return j;
            }
        }
        slot=(slot+1)&127;
    }
    return UINT32_MAX;
}

static unsigned shape_hint(const struct scan *s) {
    /* A hint collision only causes the validated parser to run again. */
    uint64_t first=0;
    if (s->length>=8) memcpy(&first,s->source,8);
    if (s->length<=112) return (unsigned)((first*UINT64_C(11400714819323198485))>>53);
    /* Large records frequently reorder fields. A bounded lexical prediction
     * hashes key suffixes in order. Only shape_scan can confirm its guess:
     * escaped quotes, whitespace and suffix collisions remain harmless. */
    uint32_t hash=2166136261u;
    const unsigned char *p=s->source;
    unsigned pos=2;
    if (s->vector) {
        while (pos+16<s->length) {
            __m128i a=_mm_loadu_si128((const __m128i_u *)(p+pos));
            __m128i b=_mm_loadu_si128((const __m128i_u *)(p+pos+1));
            __m128i mask=_mm_and_si128(_mm_cmpeq_epi8(a,_mm_set1_epi8('"')),
                                       _mm_cmpeq_epi8(b,_mm_set1_epi8(':')));
            for (unsigned bits=(unsigned)_mm_movemask_epi8(mask);bits;bits&=bits-1) {
                unsigned i=pos+(unsigned)__builtin_ctz(bits);
                hash=(hash^(p[i-1]|(unsigned)p[i-2]<<8))*16777619u;
            }
            pos+=16;
        }
    }
    for (;pos+1<s->length;pos++)
        if (p[pos]=='"' && p[pos+1]==':')
            hash=(hash^(p[pos-1]|(unsigned)p[pos-2]<<8))*16777619u;
    return (hash*2654435761u)>>21;
}
static bool same_shape(const struct shape *shape,const struct scan *s) {
    if (s->count!=shape->n) return false;
    for (unsigned j=0;j<s->count;j++) {
        const struct node *n=s->nodes+j;
        const struct shape_field *f=shape->field+j;
        if (n->kind!=f->kind || n->parent!=f->parent || n->next!=f->next ||
            n->key_length!=f->length || memcmp(s->text+n->name,shape->names+f->key,f->length))
            return false;
    }
    return true;
}

/* Only called on a fully validated tree. Equal decoded names + tree layout
 * share a class even when escapes or insignificant spaces differ. */
static const struct shape *shape_intern(struct scan *s,uint32_t *spans) {
    if (!s->count || s->count>CLASS_NODES ||
        (s->nodes[0].kind!=OBJECT && s->nodes[0].kind!=ARRAY)) return NULL;
    unsigned keys=0,numbers=0,syntax=s->length;
    uint32_t hash=2166136261u;
    for (unsigned j=0;j<s->count;j++) {
        const struct node *n=s->nodes+j;
        if (n->key_length>255 || keys>=CLASS_KEYS || n->key_length>CLASS_KEYS-keys) return NULL;
        keys+=n->key_length;
        hash=(hash^(n->parent*8+n->kind))*16777619u;
        hash=(hash^n->key_length)*16777619u;
        for (unsigned k=0;k<n->key_length;k++)
            hash=(hash^s->text[n->name+k])*16777619u;
        if (n->kind!=OBJECT && n->kind!=ARRAY) syntax-=n->last-n->first;
        if (n->kind==NUMBER) spans[numbers++]=n->first|(n->last<<16);
    }
    unsigned size=atomic_load_explicit(&nclasses,memory_order_acquire);
    for (unsigned i=0;i<size;i++)
        if (classes[i].fingerprint==hash && same_shape(classes+i,s)) return classes+i;
    if (size>=CLASS_LIMIT || syntax>CLASS_PLAN ||
        atomic_flag_test_and_set_explicit(&publishing,memory_order_acquire)) return NULL;
    if (size!=atomic_load_explicit(&nclasses,memory_order_acquire)) {
        atomic_flag_clear_explicit(&publishing,memory_order_release);
        return NULL;
    }
    struct shape *shape=classes+size;
    shape->id=(unsigned char)(size+1);
    shape->fingerprint=hash;
    shape->n=(unsigned char)s->count;
    unsigned cursor=0,offset=0;
    keys=0;
    for (unsigned j=0;j<s->count;j++) {
        const struct node *n=s->nodes+j;
        struct shape_field *f=shape->field+j;
        f->kind=n->kind;
        f->parent=n->parent;
        f->next=n->next;
        f->key=keys;
        f->length=n->key_length;
        if (j) {
            struct shape_field *parent=shape->field+f->parent;
            parent->count++;
            if (parent->kind==OBJECT) {
                const unsigned char *name=s->text+n->name;
                unsigned len=f->length;
                unsigned slot=key_bucket(f->parent,len,len?name[0]:0,len?name[len-1]:0);
                while (shape->slots[slot]) slot=(slot+1)&127;
                shape->slots[slot]=(unsigned char)j;
                memcpy(shape->names+keys,name,len);
                keys+=len;
            }
        }
        if (n->kind==NUMBER) f->number=shape->numbers++;
        if (n->kind==OBJECT || n->kind==ARRAY) continue;
        unsigned gap=n->first-cursor;
        shape->plan[shape->steps++]=(struct shape_step){n->kind,gap};
        memcpy(shape->syntax+offset,s->source+cursor,gap);
        offset+=gap;
        cursor=n->last;
    }
    shape->tail=s->length-cursor;
    memcpy(shape->syntax+offset,s->source+cursor,shape->tail);
    atomic_store_explicit(&nclasses,size+1,memory_order_release);
    atomic_flag_clear_explicit(&publishing,memory_order_release);
    return shape;
}

/* Validate every syntax byte against a previously checked structure. Every
 * value is scanned and validated anew. A different structure, key order or
 * lexical spelling simply restarts the normal scanner from byte zero. */
static bool shape_scan(struct scan *s,const struct shape *shape,uint32_t *spans) {
    const unsigned char *pattern=shape->syntax;
    unsigned p=0,numbers=0;
    for (unsigned i=0;i<shape->steps;i++) {
        unsigned gap=shape->plan[i].gap;
        if (gap>=s->length-p || memcmp(pattern,s->source+p,gap)) return false;
        p+=gap;
        pattern+=gap;
        switch (shape->plan[i].kind) {
        case NUMBER:
            s->pos=p;
            if (!number(s)) return false;
            spans[numbers++]=p|(s->pos<<16);
            p=s->pos;
            break;
        case STRING:
            s->pos=p;
            s->used=0;
            if (!quoted(s)) return false;
            p=s->pos;
            break;
        case BOOLEAN:
            if (s->length-p>=4 && !memcmp(s->source+p,"true",4)) p+=4;
            else if (s->length-p>=5 && !memcmp(s->source+p,"false",5)) p+=5;
            else return false;
            break;
        case NIL:
            if (s->length-p<4 || memcmp(s->source+p,"null",4)) return false;
            p+=4;
            break;
        default: return false;
        }
    }
    if (shape->tail!=s->length-p || memcmp(pattern,s->source+p,shape->tail)) return false;
    s->count=shape->n;
    return true;
}
