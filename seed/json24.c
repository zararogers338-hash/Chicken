/* std.json 0.24: validated, stateless UTF-8 scanner for the system byte channel.
 * The interpreter never hands us a guest pointer. Operation 73 returns a packed
 * preorder index; 74 validates only. Failure to index invokes the Kun parser. */
#include <stdint.h>
#include "kfc_heap.h"
#include <emmintrin.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>

struct result { long value; unsigned long written; };

enum { OBJECT=1, ARRAY, STRING, NUMBER, BOOLEAN, NIL };
enum { MAX_NODES=4096, MAX_DEPTH=64, MAX_BYTES=65536 };

struct node {
    unsigned first, last, next, kind;
    unsigned parent, name, key_length, value_length;
};

struct scan {
    const unsigned char *source;
    unsigned length, pos, count, limit;
    unsigned char *text;
    unsigned used;
    unsigned short *slots;
    struct node *nodes;
    /* Set only by the compact API. Collect numeric diagnostics in the
     * existing scan, without a second pass over every node and byte. */
    const kfc_cell *guest;
    unsigned int_errors;
    bool vector;
};

static int peek(const struct scan *s) {
    return s->pos < s->length ? s->source[s->pos] : -1;
}

static int json18_enabled(void) {
    static int enabled;
    if (!enabled) {
        const char *flag=getenv("KUN_JSON_TRANSIENT");
        enabled=flag && !strcmp(flag,"off") ? -1 : 1;
    }
    return enabled>0;
}

static void space(struct scan *s) {
    while (s->pos < s->length) {
        unsigned c = s->source[s->pos];
        if (c!=' ' && c!='\t' && c!='\n' && c!='\r') break;
        s->pos++;
    }
}

static bool digit(int c) { return c >= '0' && c <= '9'; }

/* Compare sixteen lanes per step. Tails shorter than an SSE2 vector
 * never cause a speculative load beyond a managed source string. */
__attribute__((used)) static const char simd_abi[]="KUN2911_SIMD_V1";
#ifdef KUN2911_TEST
static unsigned long vector_digits,vector_ascii;
#define COUNT_LANES(counter,n) (counter+=(n))
#else
#define COUNT_LANES(counter,n) ((void)0)
#endif
static bool digits(struct scan *s) {
    unsigned start=s->pos;
    if (s->vector) while (s->length-s->pos>=16) {
        __m128i b=_mm_loadu_si128((const __m128i_u *)(s->source+s->pos));
        __m128i a=_mm_cmpgt_epi8(b,_mm_set1_epi8('0'-1));
        __m128i z=_mm_cmpgt_epi8(_mm_set1_epi8('9'+1),b);
        unsigned stop=(unsigned)_mm_movemask_epi8(_mm_and_si128(a,z))^65535u;
        unsigned step=stop ? (unsigned)__builtin_ctz(stop) : 16;
        COUNT_LANES(vector_digits,step);
        s->pos+=step;
        if (stop) return s->pos>start;
    }
    while (digit(peek(s))) s->pos++;
    return s->pos > start;
}

static unsigned packed_int(const kfc_cell *,unsigned,kfc_cell *);

static bool number(struct scan *s) {
    unsigned start=s->pos;
    bool decimal=false;
    if (peek(s)=='-') s->pos++;
    if (peek(s)=='0') s->pos++;
    else if (!digits(s)) return false;
    if (peek(s)=='.') {
        decimal=true;
        s->pos++;
        if (!digits(s)) return false;
    }
    if (peek(s)=='e' || peek(s)=='E') {
        decimal=true;
        s->pos++;
        if (peek(s)=='-' || peek(s)=='+') s->pos++;
        if (!digits(s)) return false;
    }
    if (s->guest && (decimal || s->pos-start>18)) {
        kfc_cell unused;
        unsigned why=packed_int(s->guest+start,s->pos-start,&unused);
        if (why) s->int_errors|=1u<<why;
    }
    return true;
}

static int hex4(struct scan *s) {
    int code=0;
    if (s->length-s->pos < 4) return -1;
    for (unsigned i=0; i<4; i++) {
        int c=s->source[s->pos++];
        if (digit(c)) c-='0';
        else if (c>='A' && c<='F') c-='A'-10;
        else if (c>='a' && c<='f') c-='a'-10;
        else return -1;
        code=16*code+c;
    }
    return code;
}

static bool escape(struct scan *s) {
    if (s->pos==s->length) return false;
    unsigned c=s->source[s->pos++];
    switch (c) {
        case '"': case '\\': case '/': break;
        case 'b': c='\b'; break;
        case 'n': c='\n'; break;
        case 'r': c='\r'; break;
        case 'f': c='\f'; break;
        case 't': c='\t'; break;
        case 'u': {
            int cp=hex4(s);
            if (cp<0 || (cp>=0xdc00 && cp<=0xdfff)) return false;
            if (cp>=0xd800 && cp<=0xdbff) {
                if (s->length-s->pos < 6 || s->source[s->pos]!='\\' ||
                    s->source[s->pos+1]!='u') return false;
                s->pos+=2;
                int low=hex4(s);
                if (low<0xdc00 || low>0xdfff) return false;
                cp=0x10000+(cp-0xd800)*1024+(low-0xdc00);
            }
            c=(unsigned)cp;
            break;
        }
        default: return false;
    }
    /* Every decoded string is no longer than its consumed source, including
     * surrogate pairs. text has length bytes, and used never exceeds pos. */
    unsigned char *b=s->text;
    if (c<128) b[s->used++]=c;
    else {
        if (c<0x800) b[s->used++]=0xc0+(c>>6);
        else {
            if (c<0x10000) b[s->used++]=0xe0+(c>>12);
            else {
                b[s->used++]=0xf0+(c>>18);
                b[s->used++]=0x80+((c>>12)&63);
            }
            b[s->used++]=0x80+((c>>6)&63);
        }
        b[s->used++]=0x80+(c&63);
    }
    return true;
}

/* Only quoted strings can contain non-ASCII input. Reject overlong forms,
 * lone continuation bytes, surrogate encodings and codepoints above U+10FFFF. */
static bool quoted(struct scan *s) {
    if (peek(s)!='"') return false;
    s->pos++;
    while (s->pos<s->length) {
        /* Keep the cursors in registers for unescaped ASCII runs. */
        unsigned pos=s->pos, used=s->used;
        if (s->vector) while (s->length-pos>=16) {
            __m128i block=_mm_loadu_si128((const __m128i_u *)(s->source+pos));
            __m128i quotes=_mm_cmpeq_epi8(block,_mm_set1_epi8('"'));
            __m128i escapes=_mm_cmpeq_epi8(block,_mm_set1_epi8(92));
            /* Signed comparison also stops at each non-ASCII byte. */
            __m128i utf8=_mm_cmpgt_epi8(_mm_set1_epi8(32),block);
            unsigned bits=(unsigned)_mm_movemask_epi8(_mm_or_si128(_mm_or_si128(escapes,quotes),utf8));
            unsigned run=bits ? (unsigned)__builtin_ctz(bits) : 16;
            /* The extra decoded bytes are within the local scratch space:
             * used <= pos and the input has at least sixteen bytes left. */
            _mm_storeu_si128((__m128i_u *)(s->text+used),block);
            COUNT_LANES(vector_ascii,run);
            pos+=run;
            used+=run;
            if (bits) break;
        }
        while (pos<s->length) {
            unsigned c=s->source[pos++];
            if (c=='"') { s->pos=pos; s->used=used; return true; }
            if (c=='\\' || c>=128 || c<32) break;
            s->text[used++]=(unsigned char)c;
        }
        s->pos=pos;
        s->used=used;
        unsigned char c=s->source[pos-1];
        if (c>=32 && c<128 && c!='\\') return false;
        if (c<32) return false;
        if (c=='\\') {
            if (!escape(s)) return false;
            continue;
        }
        s->text[s->used++]=c;
        if (c<0xc2 || c>0xf4) return false;
        unsigned remaining = c<0xe0 ? 1 : c<0xf0 ? 2 : 3;
        if (s->length-s->pos < remaining) return false;
        unsigned char second=s->source[s->pos];
        if ((c==0xe0 && second<0xa0) || (c==0xed && second>0x9f) ||
            (c==0xf0 && second<0x90) || (c==0xf4 && second>0x8f)) return false;
        while (remaining--) {
            unsigned char tail=s->source[s->pos++];
            if ((tail&0xc0)!=0x80) return false;
            s->text[s->used++]=tail;
        }
    }
    return false;
}

static bool unique_key(struct scan *s, unsigned id) {
    const struct node *node=&s->nodes[id];
    uint32_t hash=2166136261u ^ node->parent;
    const unsigned char *key=s->text+node->name;
    for (unsigned i=0; i<node->key_length; i++)
        hash=(hash^key[i])*16777619u;
    unsigned size=2*s->limit;
    unsigned slot=(unsigned)(((uint64_t)hash*size)>>32);
    while (s->slots[slot]) {
        const struct node *other=&s->nodes[s->slots[slot]];
        if (other->parent==node->parent && other->key_length==node->key_length &&
            !memcmp(s->text+other->name,key,node->key_length)) return false;
        if (++slot==size) slot=0;
    }
    /* id=0 is the root and cannot be an object member. */
    s->slots[slot]=(unsigned short)id;
    return true;
}

static bool parse_value(struct scan *s, unsigned depth, unsigned parent, unsigned key_start) {
    if (s->count>=s->limit) return false;
    unsigned id=s->count++;
    struct node *n=&s->nodes[id];
    n->first=s->pos;
    n->parent=parent;
    n->name=key_start;
    n->key_length=s->used-key_start;
    n->value_length=0;
    /* An object with only one member cannot contain duplicate keys. Defer
     * its hash insertion until the second child, including after a subtree. */
    if (depth && s->nodes[parent].kind==OBJECT && id>parent+1) {
        if (s->nodes[parent+1].next==id && !unique_key(s,parent+1)) return false;
        if (!unique_key(s,id)) return false;
    }
    int c=peek(s);
    if (c=='"') {
        n->kind=STRING;
        unsigned start=s->used;
        if (!quoted(s)) return false;
        n->value_length=s->used-start;
    } else if (c=='{' || c=='[') {
        if (depth>=MAX_DEPTH) return false;
        int end=c=='{' ? '}' : ']';
        n->kind=c=='{' ? OBJECT : ARRAY;
        s->pos++;
        space(s);
        if (peek(s)!=end) {
            for (;;) {
                unsigned start=s->used;
                if (c=='{') {
                    if (!quoted(s)) return false;
                    space(s);
                    if (peek(s)!=':') return false;
                    s->pos++;
                    space(s);
                }
                if (!parse_value(s,depth+1,id,start)) return false;
                space(s);
                if (peek(s)==end) break;
                if (peek(s)!=',') return false;
                s->pos++;
                space(s);
            }
        }
        s->pos++;
    } else if (c=='t' || c=='f' || c=='n') {
        const char *word=c=='t' ? "true" : c=='f' ? "false" : "null";
        unsigned length=c=='f' ? 5 : 4;
        if (s->length-s->pos < length || memcmp(s->source+s->pos,word,length)) return false;
        s->pos+=length;
        n->kind=c=='n' ? NIL : BOOLEAN;
    } else {
        if (!number(s)) return false;
        n->kind=NUMBER;
    }
    n->last=s->pos;
    n->next=s->count;
    return true;
}

struct result kun_json(unsigned op,unsigned arg,unsigned char *buf,unsigned long capacity) {
    struct result result={-1,0};
    if ((op!=73 && op!=74) || capacity>MAX_BYTES || !buf) return result;
    unsigned n=op==73 ? arg : (unsigned)capacity;
    if (n>capacity || n>65535u+(op==74) || (op==74 && arg)) return result;
    if (n==0) return (struct result){0,0};
    /* A JSON value needs at least one byte and every additional value at
     * least another byte for a delimiter. Only allocate for this upper bound. */
    unsigned limit=n/2+1;
    if (limit>MAX_NODES) limit=MAX_NODES;
    size_t node_bytes=limit*sizeof(struct node);
    size_t slot_bytes=2*limit*sizeof(unsigned short);
    size_t bytes=node_bytes+slot_bytes+n;
    struct node local_nodes[128];
    unsigned short local_slots[256];
    unsigned char local_text[256];
    unsigned char *data=NULL;
    struct scan s={.source=buf,.length=n,.limit=limit,.nodes=local_nodes,
                   .slots=local_slots,.text=local_text};
    if (n>255) {
        data=malloc(bytes);
        if (!data) return result;
        s.nodes=(void *)data;
        s.slots=(void *)(data+node_bytes);
        s.text=data+node_bytes+slot_bytes;
    }
    memset(s.slots,0,slot_bytes);
    space(&s);
    bool ok=parse_value(&s,0,0,0);
    space(&s);
    if (!ok || s.pos!=n) result=(struct result){0,0};
    else if (op==74) result=(struct result){1,0};
    else {
        unsigned wide=n>255;
        unsigned size=(wide?11:6)*s.count+s.used;
        if (size<=capacity) {
            unsigned char *out=buf;
            for (unsigned i=0; i<s.count; i++) {
                const struct node *e=&s.nodes[i];
                *out++=e->kind;
                unsigned fields[]={e->first,e->last,e->next,e->key_length,e->value_length};
                for (unsigned j=0;j<5;j++) {
                    *out++=(unsigned char)fields[j];
                    if (wide) *out++=(unsigned char)(fields[j]>>8);
                }
                unsigned count=e->key_length+e->value_length;
                memcpy(out,s.text+e->name,count);
                out+=count;
            }
            result=(struct result){s.count,size};
        }
    }
    free(data);
    return result;
}

/* 0.26: strict single-record projection for the dataset runtime.
 * No KFC handles here: the borrowed input and decoded scratch space live
 * only until lookup returns. An owned index is available for repeated reads. */
static bool index_record(struct scan *s) {
    memset(s->slots,0,2*s->limit*sizeof *s->slots);
    space(s);
    if (!parse_value(s,0,0,0)) return false;
    space(s);
    return s->pos==s->length;
}

/* Decode the UTF-8 *pointer*, not a JSON string literal. A pointer may
 * contain every Unicode scalar including NUL. Only ~0 and ~1 escape. */
static bool pointer_valid(const unsigned char *p, size_t n) {
    if (!n) return true;
    if (!p || p[0]!='/') return false;
    for (size_t i=1;i<n;) {
        unsigned c=p[i++];
        if (c=='~') {
            if (i==n || (p[i]!='0' && p[i]!='1')) return false;
            ++i;
        } else if (c>=128) {
            if (c<0xc2 || c>0xf4) return false;
            unsigned bytes=c<0xe0 ? 1 : c<0xf0 ? 2 : 3;
            if (n-i<bytes || (c==0xe0 && p[i]<0xa0) || (c==0xed && p[i]>0x9f)
                || (c==0xf0 && p[i]<0x90) || (c==0xf4 && p[i]>0x8f)) return false;
            while (bytes--) if ((p[i++]&0xc0)!=0x80) return false;
        }
    }
    return true;
}

int kun26_pointer(const unsigned char *path,size_t plen) { return pointer_valid(path,plen)?1:0; }

/* Compare against the decoded key, including embedded NULs. */
static bool pointer_eq(const unsigned char *p, size_t n, const unsigned char *key, size_t len) {
    if (n<len || n>len*2) return false;
    if (n==len) return !memcmp(p,key,len) && !memchr(p,'~',len);
    size_t j=0;
    for (size_t i=0;i<n && j<len;) {
        unsigned c=p[i++];
        if (c=='~') c=p[i++]=='0'?'~':'/';
        if (c!=key[j++]) return false;
        if (j==len) return i==n;
    }
    return false;
}

static int pointer_int(const unsigned char *p,size_t n,int64_t *number_out) {
    bool neg=p[0]=='-';
    uint64_t value=0,limit=neg ? UINT64_C(1)<<63 : INT64_MAX;
    for (size_t i=neg;i<n;i++) {
        unsigned d=(unsigned)p[i]-'0';
        if (d>9 || value>(limit-d)/10) return -4;
        value=value*10+d;
    }
    *number_out=value>INT64_MAX?INT64_MIN:(neg?-(int64_t)value:(int64_t)value);
    return 0;
}

static int project(const struct scan *s,const unsigned char *path,size_t plen,
                   unsigned mode,unsigned char *out,size_t capacity,size_t *length,int64_t *number_out) {
    if (!mode) { *length=0; return 0; }
    if (!pointer_valid(path,plen)) return -2;
    unsigned id=0;
    for (size_t start=0;start<plen;) {
        ++start;
        size_t end=start;
        while (end<plen && path[end]!='/') ++end;
        const unsigned char *token=path+start;
        size_t len=end-start;
        const struct node *parent=s->nodes+id;
        ++id;
        if (parent->kind==OBJECT) {
            while (id<parent->next) {
                const struct node *child=s->nodes+id;
                if (pointer_eq(token,len,s->text+child->name,child->key_length)) break;
                id=child->next;
            }
        } else if (parent->kind==ARRAY) {
            if (!len || (len>1 && token[0]=='0')) return -3;
            unsigned index=0;
            for (size_t i=0;i<len;i++) {
                if (!digit(token[i])) return -3;
                index=index*10+token[i]-'0';
                if (index>=s->count) return -3;
            }
            while (index>0 && id<parent->next) {
                id=s->nodes[id].next;
                --index;
            }
        } else return -3;
        if (id>=parent->next) return -3;
        start=end;
    }
    const struct node *node=s->nodes+id;
    size_t len=node->last-node->first;
    const unsigned char *data=s->source+node->first;
    if (mode==3) {
        if (node->kind!=NUMBER) return -4;
        int rc=pointer_int(data,len,number_out);
        if (rc==0) *length=0;
        return rc;
    }
    if (mode==2) {
        if (node->kind!=STRING) return -4;
        data=s->text+node->name+node->key_length;
        len=node->value_length;
    } else if (mode!=1) return -4;
    if (len>capacity || (len && !out)) return -5;
    if (len) memmove(out,data,len);
    *length=len;
    return 0;
}

static struct scan *create_index(const unsigned char *src, size_t len, bool copy) {
    if (!src || !len || len>MAX_BYTES) return NULL;
    unsigned limit=(unsigned)len/2+1;
    if (limit>MAX_NODES) limit=MAX_NODES;
    size_t bytes=sizeof(struct scan)+limit*(sizeof(struct node)+2*sizeof(unsigned short))+len+(copy?len:0);
    struct scan *s=malloc(bytes);
    if (!s) return NULL;
    *s=(struct scan){.source=src,.length=(unsigned)len,.limit=limit};
    s->nodes=(void *)(s+1);
    s->slots=(void *)(s->nodes+limit);
    s->text=(void *)(s->slots+2*limit);
    if (copy) s->source=memcpy(s->text+len,src,len);
    if (!index_record(s)) { free(s); return NULL; }
    return s;
}

void *kun26_document(const unsigned char *src,size_t n) {
    return create_index(src,n,true);
}

void kun26_free(void *doc) { free(doc); }

int kun26_lookup(const void *doc,const unsigned char *path,size_t plen,
                 unsigned mode,unsigned char *out,size_t capacity,size_t *length,int64_t *number_out) {
    if (!doc || !length || !number_out) return -1;
    return project(doc,path,plen,mode,out,capacity,length,number_out);
}

int kun26_select(const unsigned char *src,size_t n,const unsigned char *path,size_t plen,
                 unsigned mode,unsigned char *out,size_t capacity,size_t *length,int64_t *number_out) {
    if (!src || !n || n>MAX_BYTES || !length || !number_out) return -1;
    if (n<=511) {
        struct node nodes[256];
        unsigned short slots[512];
        unsigned char scratch[512];
        struct scan s={.source=src,.length=(unsigned)n,.limit=(unsigned)n/2+1,
                       .text=scratch,.slots=slots,.nodes=nodes};
        if (!index_record(&s)) return -1;
        return project(&s,path,plen,mode,out,capacity,length,number_out);
    }
    struct scan *s=create_index(src,n,false);
    if (!s) return -1;
    int rc=project(s,path,plen,mode,out,capacity,length,number_out);
    free(s);
    return rc;
}

/* CHN3 0.25. Fast calls from an authenticated std.json translation unit.
 * v points to the caller's argument slots. A failure returns 0 WITHOUT
 * changing any guest cell, including the KFC counters and the result slot.
 * The slow path can allocate, collect and report failures at the usual sites. */
static inline void unpack(kfc_cell *out,const unsigned char *src,unsigned len) {
    unsigned i=0;
    for (;i+4<=len;i+=4) {
        out[i]=src[i];
        out[i+1]=src[i+1];
        out[i+2]=src[i+2];
        out[i+3]=src[i+3];
    }
    for (;i<len;i++) out[i]=src[i];
}

static unsigned make_string(struct kfc_arena *a, const unsigned char *s, unsigned len) {
    if (!len) return KFC_EMPTY_STRING;
    unsigned ptr=kfc_alloc(a,len,KFC_SCALAR,0);
    unpack(a->m+ptr+1,s,len);
    return ptr;
}

/* Pre-expanded literals avoid byte-to-word conversion for labels. Each
 * node still owns a distinct managed string, just like the Kun implementation. */
static const kfc_cell names[][7]={
    {0},{'o','b','j','e','c','t'},{'a','r','r','a','y'},
    {'s','t','r','i','n','g'},{'n','u','m','b','e','r'},
    {'b','o','o','l','e','a','n'},{'n','u','l','l'}
};
static const unsigned lengths[]={0,6,5,6,6,7,4};

static inline unsigned label(struct kfc_arena *a,unsigned kind) {
    unsigned len=lengths[kind], p=kfc_alloc(a,len,KFC_SCALAR,0);
    memcpy(a->m+p+1,names[kind],len*sizeof(kfc_cell));
    return p;
}

/* The compiler enables the adaptive object budget only for typed, private,
 * counter-free code. The public heap and explicit gcstep stay exact. */
static bool ephemeral18(const struct kfc_arena *a) {
    return a->young && kun298_cards.object_budget && !a->m[KFC_STEP] && json18_enabled();
}

static int materialize(struct kfc_arena *a, kfc_cell *v, const struct scan *s,bool batch) {
    const unsigned n=s->length, count=s->count;
    const unsigned width=n>255 ? 11 : 6;
    unsigned capacity=n+width*s->limit;
    if (capacity>MAX_BYTES) capacity=MAX_BYTES;
    if (width*count+s->used>capacity) return 0;
    /* A direct scan has no need for the slow channel or freeze buffers.
     * When allocations are observable, reproduce them and every label.
     * Otherwise each distinct immutable kind name is allocated just once
     * in this document. The six mutable arrays are still independent. */
    bool lean=ephemeral18(a);
    unsigned shared[NIL+1]={0},seen=0;
    unsigned blocks=lean?8:10;
    unsigned payload=6*count+s->used+3+8+(lean?0:capacity+n);
    for (unsigned i=0;i<count;i++) {
        const struct node *node=&s->nodes[i];
        blocks+=(node->key_length!=0)+(node->value_length!=0);
        unsigned flag=1u<<node->kind;
        if (!lean || !(seen&flag)) {
            ++blocks;
            payload+=lengths[node->kind];
            seen|=flag;
        }
    }
    if (!kfc_reserve(a,blocks,payload) && !(batch && kfc_json_reserve(a,blocks,payload,v[0]))) return 0;
    kfc_cell *m=a->m;
    if (!lean) kfc_alloc(a,capacity,KFC_SCALAR,0);
    unsigned arrays[6];
    for (unsigned i=0;i<6;i++) arrays[i]=kfc_alloc(a,count,i<3?KFC_SCALAR:KFC_REFS,0);
    if (!lean) kfc_alloc(a,n,KFC_SCALAR,0);
    for (unsigned i=0;i<count;i++) {
        const struct node *node=&s->nodes[i];
        const unsigned char *key=s->text+node->name;
        unsigned kind=node->kind;
        m[arrays[0]+1+i]=node->first;
        m[arrays[1]+1+i]=node->last;
        m[arrays[2]+1+i]=node->next;
        if (!lean || !shared[kind]) shared[kind]=label(a,kind);
        m[arrays[3]+1+i]=shared[kind];
        m[arrays[4]+1+i]=make_string(a,key,node->key_length);
        m[arrays[5]+1+i]=make_string(a,key+node->key_length,node->value_length);
    }
    unsigned result=kfc_alloc(a,3,KFC_RECORD,6);
    unsigned doc=kfc_alloc(a,8,KFC_RECORD,127);
    m[doc+1]=v[0];
    for (unsigned i=0;i<6;i++) m[doc+2+i]=arrays[i];
    m[doc+8]=count;
    m[result+1]=0;
    m[result+2]=doc;
    m[result+3]=0;
    kfc_publish(a);
    v[0]=result;
    return 1;
}

/* A Kun UTF-8 string stores each byte in a 64-bit guest cell. Validate
 * every upper bit before using the compact local view. SSE2 is part of
 * the x86-64 baseline. The last load never extends beyond the input. */
static inline bool narrow(unsigned char *out,const kfc_cell *src,unsigned n) {
    unsigned i=0;
    if (n>=8) {
        __m128i high=_mm_setzero_si128();
        for (;i+8<=n;i+=8) {
            const __m128i_u *ptr=(const __m128i_u *)(src+i);
            __m128i a=_mm_loadu_si128(ptr), b=_mm_loadu_si128(ptr+1);
            __m128i c=_mm_loadu_si128(ptr+2), d=_mm_loadu_si128(ptr+3);
            high=_mm_or_si128(high,_mm_or_si128(_mm_or_si128(a,b),_mm_or_si128(c,d)));
            __m128i words=_mm_packs_epi32(_mm_packs_epi32(a,b),_mm_packs_epi32(c,d));
            __m128i bytes=_mm_packus_epi16(words,words);
            _mm_storel_epi64((__m128i_u *)(out+i),bytes);
        }
        if (_mm_movemask_epi8(_mm_cmpeq_epi8(_mm_srli_epi64(high,8),_mm_setzero_si128()))!=65535) return false;
    }
    for (;i<n;i++) {
        if (src[i]>255) return false;
        out[i]=(unsigned char)src[i];
    }
    return true;
}

static int direct_parse(struct kfc_arena *a, kfc_cell *v, bool valid, bool batch) {
    kfc_cell *m=a->m;
    kfc_cell src=v[0];
    if (!kfc_string(m,src)) return 0;
    unsigned n=m[src];
    /* Long inputs use the existing checked channel and reference fallback. */
    if (!n || n>4096 || (m[KFC_FREE]>KFC_SMALL_SPANS && m[KFC_FREE]>4*n)) return 0;
    unsigned limit=n/2+1;
    unsigned char bytes[4096], decoded[4096];
    struct node nodes[2049];
    unsigned short slots[4098];
    if (!narrow(bytes,m+src+1,n)) return 0;
    memset(slots,0,2*limit*sizeof *slots);
    struct scan s={.source=bytes,.length=n,.limit=limit,.nodes=nodes,
                   .slots=slots,.text=decoded,.vector=n>=64 && json18_enabled()};
    space(&s);
    bool ok=parse_value(&s,0,0,0);
    space(&s);
    ok=ok && s.pos==n;
    if (!valid) return ok ? materialize(a,v,&s,batch) : 0;
    if (!kfc_reserve(a,1,n)) return 0;
    kfc_alloc(a,n,KFC_SCALAR,0);
    kfc_publish(a);
    v[0]=ok;
    return 1;
}

static inline bool is_token(const kfc_cell *m,kfc_cell ptr,unsigned kind) {
    return kfc_string(m,ptr) && m[ptr]==lengths[kind] &&
        !memcmp(m+ptr+1,names[kind],lengths[kind]*sizeof(kfc_cell));
}

static bool doc_slot(const kfc_cell *m, kfc_cell doc, kfc_cell index, unsigned kind) {
    if (!kfc_live(m,doc,KFC_RECORD) || m[doc]!=8 || m[doc-3]!=127 ||
        index>=m[doc+8] || m[doc+8]>MAX_NODES) return false;
    kfc_cell labels=m[doc+5];
    return kfc_live(m,labels,KFC_REFS) && m[labels]==m[doc+8] &&
           is_token(m,m[labels+1+index],kind);
}

static int direct_get(struct kfc_arena *a,kfc_cell *v) {
    kfc_cell *m=a->m;
    kfc_cell doc=v[0], parent=v[1], key=v[2];
    if (!doc_slot(m,doc,parent,OBJECT) || !kfc_string(m,key)) return 0;
    kfc_cell jumps=m[doc+4], keys=m[doc+6], count=m[doc+8];
    if (!kfc_live(m,jumps,KFC_SCALAR) || m[jumps]!=count ||
        !kfc_live(m,keys,KFC_REFS) || m[keys]!=count) return 0;
    kfc_cell stop=m[jumps+parent+1];
    if (stop<=parent || stop>count) return 0;
    kfc_cell found=UINT64_MAX;
    for (kfc_cell i=parent+1;i<stop;) {
        kfc_cell k=m[keys+1+i];
        if (!kfc_string(m,k)) return 0;
        if (m[k]==m[key] && !memcmp(m+k+1,m+key+1,m[k]*sizeof *m)) {
            found=i;
            break;
        }
        kfc_cell next=m[jumps+1+i];
        if (next<=i || next>stop) return 0;
        i=next;
    }
    if (!ephemeral18(a)) {
        if (!kfc_reserve(a,1,lengths[OBJECT])) return 0;
        label(a,OBJECT);
        kfc_publish(a);
    }
    v[0]=found;
    return 1;
}

static int direct_int(struct kfc_arena *a,kfc_cell *v) {
    kfc_cell *m=a->m;
    kfc_cell doc=v[0], idx=v[1];
    if (!doc_slot(m,doc,idx,NUMBER)) return 0;
    kfc_cell src=m[doc+1], starts=m[doc+2], ends=m[doc+3];
    if (!kfc_string(m,src) || !kfc_live(m,starts,KFC_SCALAR) || !kfc_live(m,ends,KFC_SCALAR)
        || m[starts]!=m[doc+8] || m[ends]!=m[doc+8]) return 0;
    kfc_cell pos=m[starts+1+idx], end=m[ends+1+idx];
    if (pos>=end || end>m[src]) return 0;
    bool negative=m[src+1+pos]=='-';
    if (negative) pos++;
    if (end==pos || end-pos>18) return 0;
    uint64_t value=0;
    for (;pos<end;pos++) {
        kfc_cell c=m[src+pos+1];
        if (c<'0' || c>'9') return 0;
        value=value*10+c-'0';
    }
    if (!kfc_reserve(a,2,9)) return 0;
    label(a,NUMBER);
    unsigned result=kfc_alloc(a,3,KFC_RECORD,4);
    m[result+1]=0;
    m[result+2]=negative ? 0-value : value;
    m[result+3]=0;
    kfc_publish(a);
    v[0]=result;
    return 1;
}

/* 0.26: read an indexed container without rebuilding it. Guard every
 * dereference, including child links on records mutated by the program.
 * The ordinary functions allocate string constants for their comparisons:
 * "array" always, then "object" only when short-circuiting did not succeed.
 * json.key performs an additional "object" check before calling json.at. */
static int direct_children(struct kfc_arena *a,kfc_cell *v,unsigned op) {
    kfc_cell *m=a->m, doc=v[0], parent=v[1];
    if (!kfc_live(m,doc,KFC_RECORD) || m[doc]!=8 || m[doc-3]!=127 ||
        parent>=m[doc+8] || m[doc+8]>MAX_NODES) return 0;
    const kfc_cell count=m[doc+8], labels=m[doc+5];
    if (!kfc_live(m,labels,KFC_REFS) || m[labels]!=count) return 0;
    kfc_cell token=m[labels+1+parent];
    if (op==38) {
        if (!kfc_string(m,token)) return 0;
        v[0]=token;
        return 1;
    }
    if (op==40) {
        const kfc_cell strings=m[doc+7];
        if (!is_token(m,token,STRING) || !kfc_live(m,strings,KFC_REFS) ||
            m[strings]!=count) return 0;
        const kfc_cell content=m[strings+parent+1];
        if (!kfc_string(m,content) || !kfc_reserve(a,2,9)) return 0;
        label(a,STRING);
        const unsigned result=kfc_alloc(a,3,KFC_RECORD,6);
        m[result+1]=0;
        m[result+2]=content;
        m[result+3]=0;
        kfc_publish(a);
        v[0]=result;
        return 1;
    }
    const bool object=!is_token(m,token,ARRAY);
    if ((object && !is_token(m,token,OBJECT)) || (op==39 && !object)) return 0;
    const kfc_cell indexes=m[doc+4];
    if (!kfc_live(m,indexes,KFC_SCALAR) || m[indexes]!=count) return 0;
    const kfc_cell stop=m[indexes+1+parent];
    if (stop<=parent || stop>count) return 0;
    kfc_cell wanted=op==37 ? UINT64_MAX : v[2];
    kfc_cell i=parent+1, steps=0;
    while (i<stop && steps<wanted) {
        const kfc_cell next=m[indexes+1+i];
        if (next<=i || next>stop) return 0;
        ++steps;
        i=next;
    }
    kfc_cell result=op==37 ? steps : (i<stop ? i : UINT64_MAX);
    if (op==39) {
        const kfc_cell keys=m[doc+6];
        if (i>=stop || !kfc_live(m,keys,KFC_REFS) || m[keys]!=count) return 0;
        result=m[keys+1+i];
        if (!kfc_string(m,result)) return 0;
    }
    unsigned need=(unsigned)object+(op==39);
    if (!kfc_reserve(a,1+need,lengths[ARRAY]+lengths[OBJECT]*need)) return 0;
    if (op==39) label(a,OBJECT);
    label(a,ARRAY);
    if (object) label(a,OBJECT);
    kfc_publish(a);
    v[0]=result;
    return 1;
}

/* 0.26: project an integer directly from a validated source record.
 * Only the byte array and the integer Result of the Kun wrapper are
 * allocated here. Failures use the original wrapper to preserve Err text. */
static int direct_select_int(struct kfc_arena *a,kfc_cell *v) {
    const kfc_cell *m=a->m;
    const kfc_cell src=v[0], pointer=v[1];
    if (!kfc_string(m,src) || !kfc_string(m,pointer)) return 0;
    const unsigned n=(unsigned)m[src], plen=(unsigned)m[pointer];
    if (!n || n+plen>4096) return 0;
    unsigned char packet[4096];
    if (!narrow(packet,m+src+1,n) || !narrow(packet+n,m+pointer+1,plen)) return 0;
    int64_t number_out=0;
    size_t length=0;
    if (kun26_select(packet,n,packet+n,plen,3,NULL,0,&length,&number_out)!=0) return 0;
    if (!kfc_reserve(a,2,n+plen+8+3)) return 0;
    kfc_alloc(a,n+plen+8,KFC_SCALAR,0);
    const unsigned result=kfc_alloc(a,3,KFC_RECORD,4);
    a->m[result+1]=0;
    a->m[result+2]=(kfc_cell)number_out;
    a->m[result+3]=0;
    kfc_publish(a);
    v[0]=result;
    return 1;
}

#include "json_compact.inc"

/* The historical entry still accepts KFC calls from older native clients.
 * New code calls kun294_kfc directly and never enters the JSON dispatcher. */
int kun25_json(kfc_cell *m,kfc_cell *v,unsigned op) {
    if (op==KFC_ALLOC || op==KFC_RESIZE || op==KFC_SWEEP)
        return kun294_kfc(m,v,op);
    if (op==95) {
        if (!v || !compact_doc(m,v[0])) return 0;
        if (!m[v[0]-3] && read_values(m,v,op)) return 1;
        /* A non-integer or P11 view can still consume the key. Complete
         * only the lookup; let the normal integer continuation diagnose. */
        return compact_use(m,v,P_LIT) ? 2 : 0;
    }
    unsigned tag=op&255, flags=0;
    if (tag>=96 && tag<=127) {
        if (tag<112 && op!=tag) return 0;
        flags=tag&15;
        if (!(flags&1) || !(flags&12)) return 0;
        op=tag<112 ? P_BUILD : ((op&~255u)|P_ARENA);
    } else if (tag>=55 && tag<=60) {
        if (tag<58 && op!=tag) return 0;
        flags=tag<58 ? tag-54 : tag-57;
        op=tag<58 ? P_BUILD : ((op&~255u)|P_ARENA);
    }
    unsigned site=(op&255)==P_ARENA ? op : 0;
    if (op==P_PARSE || op==P_BUILD || site) {
        if (site && (!((site>>8)&63) || ((site>>8)&63)>32)) return 0;
        struct kfc_arena small;
        if (!v || !kfc_open(&small,m)) return 0;
        if (compact_parse(&small,v,op!=P_PARSE,site,flags)) return 1;
        /* Re-run the ordinary parser on malformed, large or over-budget
         * documents. It owns the original error text and source offsets. */
        return 0;
    }
    if ((op>=P_GET && op<=P_LIT) || op==P_INTEGER) {
        if (!v) return 0;
        if (compact_doc(m,v[0])) return compact_use(m,v,op);
        if (op==P_LIT) return 0;
        op=op==P_GET ? 34 : (op==P_INT || op==P_INTEGER) ? 35 : op==P_AT ? 36 : 37;
    }
    /* All other allocation-based helpers request fewer than 16 blocks. */
    if (m && m[KFC_FREE]>KFC_SMALL_SPANS && op!=32 && op!=38 && op!=45) return 0;
    struct kfc_arena a;
    if (!v || !kfc_open(&a,m)) return 0;
    switch(op) {
        case 32: return direct_parse(&a,v,false,false);
        case 45: return direct_parse(&a,v,false,true);
        case 33: return direct_parse(&a,v,true,false);
        case 34: return direct_get(&a,v);
        case 35: return direct_int(&a,v);
        case 41: return direct_select_int(&a,v);
        case 36: case 37: case 38: case 39: case 40:
            return direct_children(&a,v,op);
        default: return 0;
    }
}

__attribute__((used)) const char kun296_json_marker[]="KUN296_JSON";
