/* A search prefilter, not a replacement regex engine. PCRE2 compiles the
 * original expression first. For branches with identical positive widths,
 * any successful start must satisfy four literal bytes on some branch.
 * Bracket classes are deliberately NOT used to decide success. */
#include <emmintrin.h>
enum { RX_BRANCHES=4, RX_LITERALS=32 };
struct anchors18 {
    unsigned n;
    unsigned char value[RX_LITERALS], pos[RX_LITERALS];
    __m128i repeated[4];
};
struct plan18 {
    unsigned count,width;
    struct anchors18 branch[RX_BRANCHES];
};

static int prepare18(struct plan18 *plan,const unsigned char *pattern,size_t len) {
    if(!flat_pattern(pattern,len))return 0;
    unsigned size=0;
    plan->count=1;
    struct anchors18 *a=plan->branch;
    a->n=0;
    for(size_t i=0;i<=len;i++) {
        if(i==len || pattern[i]=='|') {
            if(a->n<4 || (plan->count>1 && plan->width!=size))return 0;
            plan->width=size;
            /* Compare both ends first; remaining literals are checked
             * at scalar candidate positions before invoking PCRE2. */
            for(unsigned j=0;j<2;j++){
                unsigned slot=a->n-1-j;
                unsigned char p=a->pos[j+2],v=a->value[j+2];
                a->pos[j+2]=a->pos[slot];a->value[j+2]=a->value[slot];
                a->pos[slot]=p;a->value[slot]=v;
            }
            for(unsigned j=0;j<4;j++)a->repeated[j]=_mm_set1_epi8((char)a->value[j]);
            if(i==len)return 1;
            if(plan->count>=RX_BRANCHES)return 0;
            a=&plan->branch[plan->count++];
            a->n=size=0;
        } else {
            if(size>=RX_LITERALS)return 0;
            if(pattern[i]=='[') {
                do { i++; }while(i<len && pattern[i]!=']');
                if(i==len)return 0;
            } else {
                a->pos[a->n]=(unsigned char)size;
                a->value[a->n++]=pattern[i];
            }
            size++;
        }
    }
    return 0;
}

static inline __m128i match_four18(const unsigned char *s,const struct anchors18 *a) {
    __m128i x=_mm_cmpeq_epi8(_mm_loadu_si128((const __m128i_u *)(s+a->pos[0])),a->repeated[0]);
    __m128i y=_mm_cmpeq_epi8(_mm_loadu_si128((const __m128i_u *)(s+a->pos[1])),a->repeated[1]);
    __m128i u=_mm_cmpeq_epi8(_mm_loadu_si128((const __m128i_u *)(s+a->pos[2])),a->repeated[2]);
    __m128i v=_mm_cmpeq_epi8(_mm_loadu_si128((const __m128i_u *)(s+a->pos[3])),a->repeated[3]);
    return _mm_and_si128(_mm_and_si128(x,y),_mm_and_si128(u,v));
}

/* Prove that every byte is its own UTF-8 scalar, including NUL. */
static int ascii18(const unsigned char *s,size_t n) {
    size_t i=0;
    __m128i hi=_mm_setzero_si128();
    for(;i+16<=n;i+=16)hi=_mm_or_si128(hi,_mm_loadu_si128((const __m128i_u *)(s+i)));
    if(_mm_movemask_epi8(hi))return 0;
    for(;i<n;i++)if(s[i]>=128)return 0;
    return 1;
}

/* -1 is a clean decline. No writes to the request, no retained offsets.
 * All candidates still pass through the original expression and limits. */
static long count18(pcre2_code *re,pcre2_match_data *md,pcre2_match_context *ctx,
                    const unsigned char *pattern,size_t pn,const unsigned char *s,size_t n) {
    struct plan18 plan;
    if(n<128 || !prepare18(&plan,pattern,pn) || !ascii18(s,n))return -1;
    const size_t end=n+1-plan.width;
    size_t first=0;
    long count=0;
    for(size_t base=0;base<end;base+=16) {
        unsigned bits;
        if(end-base>=16) {
            __m128i hits=match_four18(s+base,&plan.branch[0]);
            for(unsigned i=1;i<plan.count;i++)hits=_mm_or_si128(hits,match_four18(s+base,&plan.branch[i]));
            bits=(unsigned)_mm_movemask_epi8(hits);
        } else bits=(1u<<(end-base))-1u;
        while(bits) {
            size_t at=base+(unsigned)__builtin_ctz(bits);
            bits&=bits-1;
            if(at<first)continue;
            unsigned branch=0;
            for(;branch<plan.count;branch++){
                const struct anchors18 *a=&plan.branch[branch];
                unsigned j=0;
                while(j<a->n && s[at+a->pos[j]]==a->value[j])j++;
                if(j==a->n)break;
            }
            if(branch==plan.count)continue;
            int rc=rx_match(re,s,n,at,PCRE2_ANCHORED|PCRE2_NO_UTF_CHECK,md,ctx);
            if(rc==PCRE2_ERROR_NOMATCH)continue;
            if(rc<1)return -1;
            PCRE2_SIZE *span=rx_get_ovector_pointer(md);
            if(span[0]!=at || span[1]!=at+plan.width)return -1;
            first=span[1];
            ++count;
        }
    }
    return count;
}
