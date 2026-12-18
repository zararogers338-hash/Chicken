/* Single-unit B-29 library intrinsics. No guest pointers survive a call.
 * All unsupported inputs fall back to the original checked library body.
 * Allocation folds are disabled for programs observing heap state. */
__attribute__((used)) static const char service_abi15[]="KUN2915_VALUES_V1";
enum { S15_VALID=140,S15_LEN,S15_COPY,S15_SLICE,S15_PART,S15_CONCAT,
       S15_TRY_FLOAT,S15_FLOAT,S15_DOC_FLOAT,S15_RX_NUMBER,S15_RX_STRING,
       S15_INT,S15_TRY_INT,S15_MINIFY };
struct result { long value; unsigned long written; };
extern struct result kun_regex(unsigned,unsigned,unsigned char *,unsigned long) __attribute__((weak));

static int scalar15(const cell *m,cell p) {
    return kfc_string(m,p) && (p==KFC_EMPTY_STRING || (!m[p-3] && !m[p-2]));
}
static int result15(cell *m,cell *v,cell payload) {
    struct kfc_arena a;
    if(!kfc_open(&a,m)||!kfc_reserve(&a,1,3))return 0;
    unsigned p=kfc_alloc(&a,3,KFC_RECORD,4);
    m[p+1]=0;m[p+2]=payload;m[p+3]=0;
    kfc_publish(&a);
    v[0]=p;
    return 1;
}
static int str15(cell *m,cell *v,const cell *x,unsigned n,const cell *y,unsigned k) {
    struct kfc_arena a;
    if(n+k==0){v[0]=KFC_EMPTY_STRING;return 1;}
    if(n+k>=KFC_LENGTH_LIMIT || !kfc_open(&a,m)||!kfc_reserve_value(&a,n+k,false))return 0;
    unsigned p=kfc_alloc(&a,n+k,KFC_SCALAR,0);
    if(n)memcpy(m+p+1,x,n*sizeof(cell));
    if(k)memcpy(m+p+1+n,y,k*sizeof(cell));
    kfc_publish(&a);
    v[0]=p;
    return 1;
}
/* ASCII slices need no offset translation. For other strings validate all
 * scalar boundaries before copying; never cut a multibyte sequence. */
static int text15(cell *m,cell *v,unsigned op) {
    cell p=v[0];
    if(op==S15_COPY) {
        cell at=v[1],src=v[2],lo=v[3],hi=v[4];
        if(!scalar15(m,p)||!scalar15(m,src)||p==src||lo>hi||hi>m[src]||
           at>m[p]||hi-lo>m[p]-at)return 0;
        if(hi!=lo)memcpy(m+p+1+at,m+src+1+lo,(hi-lo)*sizeof(cell));
        v[0]=at+hi-lo;
        return 1;
    }
    if(!scalar15(m,p))return 0;
    unsigned n=(unsigned)m[p];
    const cell *x=m+p+1;
    if(op==S15_PART) {
        if(v[1]>v[2]||v[2]>n)return 0;
        if(!v[1]&&v[2]==n)return 1;
        return str15(m,v,x+v[1],(unsigned)(v[2]-v[1]),NULL,0);
    }
    struct local_string a={.cells=x,.length=n};
    cell top=0;
    for(unsigned i=0;i<n;i++)top|=x[i];
    if(top>255)return 0;
    bool valid=top<128||str_valid_utf8(&a);
    if(op==S15_VALID){v[0]=valid;return 1;}
    if(!valid)return 0;
    if(op==S15_CONCAT) {
        cell q=v[1];
        if(!scalar15(m,q))return 0;
        struct local_string b={.cells=m+q+1,.length=(unsigned)m[q]};
        if(!str_valid_utf8(&b))return 0;
        return str15(m,v,x,n,b.cells,b.length);
    }
    if(op==S15_LEN) {
        if(top>=128){
            unsigned size=0;
            for(unsigned i=0;i<n;i++)size+=((x[i]&192)!=128);
            n=size;
        }
        v[0]=n;return 1;
    }
    if(op!=S15_SLICE || v[1]>v[2] || v[2]>n)return 0;
    unsigned lo=(unsigned)v[1],hi=(unsigned)v[2];
    if(top>=128) {
        unsigned left=lo,right=hi,i=0,j=0;
        for(;i<n&&j<right;i++) {
            if((x[i]&192)!=128){
                if(j==left)lo=i;
                j++;
            }
        }
        if(j<right)return 0;
        while(i<n&&(x[i]&192)==128)i++;
        hi=i;
        if(left==right)lo=hi;
    }
    if(!lo&&hi==n)return 1;
    return str15(m,v,x+lo,hi-lo,NULL,0);
}

/* Parse only the success subset of string_try_float. Keep its exact
 * coefficient, multiplication order, division and sign, including -0. */
static int decimal15(const cell *s,unsigned n,cell *bits) {
    if(n==0||n>512)return 0;
    unsigned i=0,digits=0;
    uint64_t coeff=0;
    int neg=s[0]=='-',point=0,places=0,exp=0;
    if(neg||s[0]=='+')i++;
    while(i<n&&s[i]!='e'&&s[i]!='E') {
        cell c=s[i++];
        if(c=='.'&&!point){point=1;continue;}
        if(c<'0'||c>'9'||coeff>=UINT64_C(100000000000000000))return 0;
        coeff=coeff*10+(c-'0');places+=point;digits++;
    }
    if(!digits)return 0;
    if(i<n) {
        if(++i>=n)return 0;
        int minus=s[i]=='-';
        if(minus||s[i]=='+')i++;
        if(i>=n)return 0;
        while(i<n) {
            cell d=s[i++];
            if(d<'0'||d>'9')return 0;
            exp=10*exp+(int)(d-'0');
            if(exp>places+288)return 0;
        }
        if(minus)exp=-exp;
    }
    exp-=places;
    if(exp < -288 || exp>288)return 0;
    double scale=1.0;
    for(int j=0;j<(exp<0?-exp:exp);j++)scale*=10.0;
    double x=(double)coeff;
    x=exp<0?x/scale:x*scale;
    if(neg)x=-x;
    memcpy(bits,&x,8);
    return 1;
}
static int number15(cell *m,cell *v,unsigned op) {
    cell p=v[0],first=0,last,raw;
    if(op==S15_DOC_FLOAT) {
        unsigned d;
        if(!kfc_live(m,p,KFC_RECORD)||m[p]!=8||m[p-3]!=127||m[p-2]||
           v[1]>=m[p+8]||m[p+8]>KFC_LENGTH_LIMIT)return 0;
        cell lo=m[p+2],hi=m[p+3],kinds=m[p+5];
        if(!scalar15(m,lo)||!scalar15(m,hi)||!kfc_live(m,kinds,KFC_REFS)||
           m[lo]!=m[p+8]||m[hi]!=m[p+8]||m[kinds]!=m[p+8])return 0;
        d=(unsigned)v[1]+1;
        cell k=m[kinds+d];
        static const cell number[]={'n','u','m','b','e','r'};
        if(!scalar15(m,k)||m[k]!=6||memcmp(m+k+1,number,sizeof number))return 0;
        first=m[lo+d];last=m[hi+d];p=m[p+1];
        if(!scalar15(m,p)||first>=last||last>m[p])return 0;
    } else {
        if(!scalar15(m,p))return 0;
        last=m[p];
    }
    if(!decimal15(m+p+1+first,(unsigned)(last-first),&raw))return 0;
    if(op==S15_FLOAT){v[0]=raw;return 1;}
    return result15(m,v,raw);
}

#include <emmintrin.h>
/* Baseline x86-64. The narrowing is valid only after the full-width
 * OR established that no word has any high bits set. */
static int pack17(unsigned char *out,const cell *in,unsigned n) {
    unsigned i=0;
    __m128i zero=_mm_setzero_si128(),combined=zero;
    for(;i+8<=n;i+=8) {
        __m128i a=_mm_loadu_si128((const __m128i_u *)(in+i));
        __m128i b=_mm_loadu_si128((const __m128i_u *)(in+i+2));
        __m128i c=_mm_loadu_si128((const __m128i_u *)(in+i+4));
        __m128i d=_mm_loadu_si128((const __m128i_u *)(in+i+6));
        combined=_mm_or_si128(combined,_mm_or_si128(_mm_or_si128(a,b),_mm_or_si128(c,d)));
        __m128i lo=_mm_castps_si128(_mm_shuffle_ps(_mm_castsi128_ps(a),_mm_castsi128_ps(b),0x88));
        __m128i hi=_mm_castps_si128(_mm_shuffle_ps(_mm_castsi128_ps(c),_mm_castsi128_ps(d),0x88));
        _mm_storel_epi64((__m128i_u *)(out+i),_mm_packus_epi16(_mm_packs_epi32(lo,hi),zero));
    }
    if(_mm_movemask_epi8(_mm_cmpeq_epi8(_mm_srli_epi64(combined,8),zero))!=65535)return 0;
    for(;i<n;i++) {
        if(in[i]>255)return 0;
        out[i]=(unsigned char)in[i];
    }
    return 1;
}
static void unpack17(cell *out,const unsigned char *in,unsigned n) {
    unsigned i=0;
    __m128i zero=_mm_setzero_si128();
    for(;i+8<=n;i+=8){
        __m128i part=_mm_unpacklo_epi8(_mm_loadl_epi64((const __m128i_u *)(in+i)),zero);
        __m128i a=_mm_unpacklo_epi16(part,zero),b=_mm_unpackhi_epi16(part,zero);
        _mm_storeu_si128((__m128i_u *)(out+i),_mm_unpacklo_epi32(a,zero));
        _mm_storeu_si128((__m128i_u *)(out+i+2),_mm_unpackhi_epi32(a,zero));
        _mm_storeu_si128((__m128i_u *)(out+i+4),_mm_unpacklo_epi32(b,zero));
        _mm_storeu_si128((__m128i_u *)(out+i+6),_mm_unpackhi_epi32(b,zero));
    }
    for(;i<n;i++)out[i]=in[i];
}

/* Stage one length-delimited call outside KFC. Runtime-side PCRE handles
 * are private and no pattern, capture or output aliases parser scratch. */
static int regex15(cell *m,cell *v,unsigned op) {
    if(!kun_regex)return 0;
    bool output=op==S15_RX_STRING;
    cell fn=v[0],group=output?v[1]:0,pattern=v[1+output],text=v[2+output];
    if(group>65535 || (output ? (fn<43||fn>45) : (fn!=40&&fn!=41&&fn!=42&&fn!=46)))return 0;
    cell replacement=output?v[4]:KFC_EMPTY_STRING;
    if(!scalar15(m,pattern)||!scalar15(m,text)||!scalar15(m,replacement))return 0;
    cell src[3]={pattern,text,replacement};
    if(m[pattern]>4096||m[pattern]+m[text]+m[replacement]>65524)return 0;
    static unsigned char buf[65536];
    unsigned off=12;
    for(unsigned i=0;i<3;i++) {
        unsigned size=(unsigned)m[src[i]];
        memcpy(buf+4*i,&size,4);
        const cell *s=m+src[i]+1;
        if(!pack17(buf+off,s,size))return 0;
        off+=size;
    }
    struct result r=kun_regex((unsigned)fn,(unsigned)group,buf,output?sizeof buf:off);
    if(r.value<0)return 0;
    if(!output)return result15(m,v,(cell)r.value-(fn==41));
    if(r.written>sizeof buf||r.written!=(unsigned long)r.value)return 0;
    unsigned size=(unsigned)r.written;
    struct kfc_arena a;
    if(!kfc_open(&a,m)||!(size?kfc_reserve_value(&a,size,true):kfc_reserve(&a,1,3)))return 0;
    unsigned s=KFC_EMPTY_STRING;
    if(size) {
        s=kfc_alloc(&a,size,KFC_SCALAR,0);
        unpack17(m+s+1,buf,size);
    }
    unsigned ok=kfc_alloc(&a,3,KFC_RECORD,6);
    m[ok+1]=0;m[ok+2]=s;m[ok+3]=0;
    kfc_publish(&a);
    v[0]=ok;
    return 1;
}
static int integer15(cell *m,cell *v,unsigned op) {
    cell p=v[0];
    if(!scalar15(m,p)||!m[p])return 0;
    unsigned i=0,n=(unsigned)m[p];
    const cell *s=m+p+1;
    bool negative=s[0]=='-';
    if(negative||s[0]=='+')i++;
    if(i>=n)return 0;
    cell value=0,limit=(cell)INT64_MAX+negative;
    for(;i<n;i++){
        if(s[i]<'0'||s[i]>'9')return 0;
        cell digit=s[i]-'0';
        if(value>limit/10 || (value==limit/10 && digit>limit%10))return 0;
        value=value*10+digit;
    }
    if(negative)value=0-value;
    if(op==S15_TRY_INT)return result15(m,v,value);
    v[0]=value;
    return 1;
}
static int minify15(cell *m,cell *v) {
    cell d=v[0];
    if(!kfc_live(m,d,KFC_RECORD)||m[d]!=8||m[d-3]!=127||m[d-2])return 0;
    cell source=m[d+1];
    if(!scalar15(m,source)||m[source]>65536)return 0;
    static cell out[65536];
    unsigned used=0;
    bool quoted=false,escaped=false;
    for(unsigned i=0;i<m[source];i++) {
        cell c=m[source+i+1];
        if(c>255)return 0;
        if(quoted || !(c==' '||c=='\n'||c=='\r'||c=='\t'))out[used++]=c;
        if(escaped)escaped=false;
        else if(c=='\\')escaped=true;
        else if(c=='"')quoted=!quoted;
    }
    /* Strings are immutable. The caller has already ruled out public
     * heap observers. All bytes were checked above, including escapes. */
    if(used==m[source]) {v[0]=source;return 1;}
    return str15(m,v,out,used,NULL,0);
}

#include "services2917.inc"

static int library15(cell *m,cell *v,unsigned op) {
    if(op==S17_NEXT)return next17(m,v);
    if(op==S17_LINE)return line17(m,v);
    if(op==S17_FORMAT)return format17(m,v);
    if(op==S17_COPY||op==S17_PART||op==S17_TOKEN)return http17(m,v,op);
    if(op==S15_INT||op==S15_TRY_INT)return integer15(m,v,op);
    if(op==S15_MINIFY)return minify15(m,v);
    if(op>=S15_VALID&&op<=S15_CONCAT)return text15(m,v,op);
    if(op>=S15_TRY_FLOAT&&op<=S15_DOC_FLOAT)return number15(m,v,op);
    if(op==S15_RX_NUMBER||op==S15_RX_STRING)return regex15(m,v,op);
    return 0;
}
