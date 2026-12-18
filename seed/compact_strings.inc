/* Closed, typed local strings only. Scalar KFC blocks have no pointer mask;
 * use their otherwise zero mask cell to carry a tag and logical byte count.
 * The ordinary length is still the number of allocated payload cells. */
__attribute__((used)) static const char string_capability[]="KUN299_STRINGS_V1";
#define PACK_TAG UINT64_C(0x4b39395300000000)
enum { STR_FREEZE=80, STR_CONCAT, STR_LENGTH, STR_AT, STR_EQUAL, STR_PRINT };

struct local_string {
    const cell *cells;
    const unsigned char *bytes;
    unsigned length;
};

static int str_read(const cell *m, cell p, struct local_string *s) {
    if (!kfc_string(m,p)) return 0;
    *s=(struct local_string){.cells=m+p+1,.length=(unsigned)m[p]};
    if (p==KFC_EMPTY_STRING || !m[p-3]) return 1;
    unsigned n=(unsigned)m[p-3];
    if ((m[p-3]&~UINT64_C(0xffffffff))!=PACK_TAG || !n ||
        n>=KFC_LENGTH_LIMIT || m[p]!=(n+7u)/8u) return 0;
    s->length=n;
    s->bytes=(const unsigned char *)s->cells;
    return 1;
}

static unsigned str_byte(const struct local_string *s,unsigned i) {
    return s->bytes ? s->bytes[i] : (unsigned)s->cells[i];
}

/* std.string.concat checks each argument as UTF-8 separately. A malformed
 * operand must enter string_len and its original error path. */
static int str_valid_utf8(const struct local_string *s) {
    for (unsigned i=0;i<s->length;) {
        unsigned lead=(unsigned)s->cells[i++];
        if (lead<128) continue;
        unsigned n=lead<224?1:lead<240?2:3;
        if (lead<194 || lead>244 || n>s->length-i) return 0;
        unsigned b=(unsigned)s->cells[i];
        if ((lead==224 && b<160) || (lead==237 && b>159) ||
            (lead==240 && b<144) || (lead==244 && b>143)) return 0;
        while (n--) {
            b=(unsigned)s->cells[i++];
            if (b<128 || b>191) return 0;
        }
    }
    return 1;
}

/* Both source operands are public representations; escape analysis rejects
 * an input flowing from another packed local. No raw guest address is kept.
 * A reservation never collects, so the two source coordinates remain valid. */
static int str_make(cell *m,cell *v,unsigned op) {
    struct kfc_arena a;
    struct local_string x,y={0};
    if (!kfc_open(&a,m) || !str_read(m,v[0],&x) || x.bytes) return 0;
    if (op==STR_FREEZE) {
        if (v[1]>x.length) return 0;
        x.length=(unsigned)v[1];
    } else if (!str_read(m,v[1],&y) || y.bytes) return 0;
    unsigned n=x.length+y.length;
    if (n<2 || n>=KFC_LENGTH_LIMIT) return 0;
    unsigned words=(n+7u)/8u;
    if (!kfc_reserve(&a,1,words)) return 0;
    for (unsigned j=0;j<x.length;j++) if (x.cells[j]>255) return 0;
    for (unsigned j=0;j<y.length;j++) if (y.cells[j]>255) return 0;
    if (op==STR_CONCAT && (!str_valid_utf8(&x) || !str_valid_utf8(&y))) return 0;
    unsigned p=kfc_alloc(&a,words,KFC_SCALAR,0);
    m[p-3]=PACK_TAG|n;
    m[p+words]=0;
    unsigned char *bytes=(unsigned char *)(m+p+1);
    for (unsigned j=0;j<x.length;j++) bytes[j]=(unsigned char)x.cells[j];
    for (unsigned j=0;j<y.length;j++) bytes[x.length+j]=(unsigned char)y.cells[j];
    kfc_publish(&a);
    v[0]=p;
    return 1;
}

#include "io2914.inc"
static int kun299_string(cell *m,cell *v,unsigned op) {
    if (!m || !v || m[KFC_FRONTIER]>=KFC_HEAP_END ||
        m[0]<KFC_FRAME_BASE || m[0]>=KFC_CALL_LIMIT) return 0;
    if (op==STR_FREEZE || op==STR_CONCAT) return str_make(m,v,op);
    struct local_string a,b;
    if (!str_read(m,v[0],&a)) return 0;
    if (op==STR_EQUAL) {
        if (!str_read(m,v[1],&b) || (!a.bytes && !b.bytes)) return 0;
        unsigned same=a.length==b.length;
        if (same && a.bytes && b.bytes)
            same=!memcmp(a.bytes,b.bytes,a.length);
        else if (same) {
            for (unsigned i=0;i<a.length;i++)
                if (str_byte(&a,i)!=str_byte(&b,i)) { same=0; break; }
        }
        v[0]=same;
    } else if (!a.bytes) return 0;
    else if (op==STR_LENGTH) v[0]=a.length;
    else if (op==STR_AT) {
        if (v[1]>=a.length) {
            /* Preserve hcl_index's ordinary invalid-index diagnostic state. */
            m[3]=v[1]; m[4]=a.length; m[14]=0; m[15]=v[0];
            return 2;
        }
        v[0]=a.bytes[v[1]];
    } else if (op==STR_PRINT) {
        return text_write_all(a.bytes,a.length);
    } else return 0;
    return 1;
}
#undef PACK_TAG
