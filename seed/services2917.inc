/* B-29 guarded service calls. These use no layout assumptions outside the
 * exact standard bodies and type declarations recognized by b29_builtins.py. */
__attribute__((used)) static const char service_abi17[]="KUN2917_SERVICES_V1";
enum { S17_NEXT=154, S17_COPY, S17_PART, S17_LINE, S17_FORMAT, S17_TOKEN };

/* Round-robin, no I/O or timers. Check every eligible task before publishing
 * a result. If a wait or deadline matters, the Kun scheduler must still poll
 * all descriptors and diagnose blocked joins in its original order. */
static int next17(cell *m,cell *v) {
    cell q=v[0];
    if(!kfc_live(m,q,KFC_RECORD)||m[q]!=20||m[q-3]!=1048560||m[q-2])return 0;
    cell n=m[q+1],live=m[q+2],cursor=m[q+3];
    if(!live||live>n||n>256||cursor>n)return 0;
    cell jobs=m[q+5],parents=m[q+7],deadlines=m[q+8],watch=m[q+9];
    if(!scalar15(m,jobs)||!scalar15(m,parents)||!scalar15(m,deadlines)||
       !scalar15(m,watch)||m[jobs]!=257||m[parents]!=257||
       m[deadlines]!=257||m[watch]!=257)return 0;
    unsigned id=(unsigned)cursor, selected=0;
    for(unsigned k=0;k<n;k++) {
        if(++id>n)id=1;
        if((int64_t)m[jobs+1+id]<=0)continue;
        cell parent=m[parents+1+id];
        if(parent>n)return 0;
        if(m[jobs+1+parent])continue;
        if(m[deadlines+1+id]||(int64_t)m[watch+1+id]>=0)return 0;
        if(!selected)selected=id;
    }
    if(!selected)return 0;
    /* Keep the checked monotonic clock read and the exact one-cell scratch
     * allocation of os_monotonic_ms. No timer value can affect this path. */
    long rc,ts[2];
    __asm__ volatile("syscall" : "=a"(rc) : "a"(228L),"D"(1L),"S"(ts)
                     : "rcx","r11","memory");
    if(rc || ts[0]<0 || ts[0]>INT64_MAX/1000-1)return 0;
    struct kfc_arena a;
    if(!kfc_open(&a,m)||!kfc_reserve(&a,1,1))return 0;
    unsigned scratch=kfc_alloc(&a,1,KFC_SCALAR,0);
    m[scratch+1]=0;
    kfc_publish(&a);
    m[q+3]=v[0]=selected;
    return 1;
}

/* Only complete, valid CRLF lines wholly resident in the existing receive
 * buffer. A split CRLF, invalid octet or allocation boundary leaves all
 * fields unchanged, so the reference scanner can resume at the same byte. */
static int line17(cell *m,cell *v) {
    cell p=v[0];
    if(!kfc_live(m,p,KFC_RECORD)||m[p]!=6||m[p-3]!=34||m[p-2])return 0;
    cell b=m[p+2],start=m[p+3],stop=m[p+4],budget=m[p+5];
    if(!scalar15(m,b)||start>stop||stop>m[b]||stop-start<2||
        budget<2||budget>8192||!scalar15(m,m[p+6])||m[m[p+6]])return 0;
    const cell *line=m+b+1+start;
    unsigned i=0;
    for(;i+2<=budget&&i+2<=stop-start;i++) {
        cell c=line[i];
        if(c==13) {
            if(line[i+1]!=10 || !str15(m,v,line,i,NULL,0))return 0;
            m[p+3]=start+i+2;
            m[p+5]=budget-i-2;
            return 1;
        }
        if((c<32&&c!=9)||c>126)return 0;
    }
    return 0;
}

static int http17(cell *m,cell *v,unsigned op) {
    cell p=v[0],lo=v[1],hi=v[2];
    if(!scalar15(m,p))return 0;
    if(op==S17_COPY) {
        cell src=hi;
        if(!scalar15(m,src)||src==p||lo>m[p]||m[src]>m[p]-lo)return 0;
        if(m[src])memcpy(m+p+1+lo,m+src+1,m[src]*sizeof(cell));
        v[0]=lo+m[src];
        return 1;
    }
    if(lo>hi||hi>m[p])return 0;
    const cell *s=m+p+1+lo;
    unsigned n=(unsigned)(hi-lo);
    if(op==S17_PART) {
        bool lower=v[3]!=0;
        if(!str15(m,v,s,n,NULL,0))return 0;
        if(lower)for(unsigned i=1;i<=n;i++) {
            cell c=m[v[0]+i];
            if(c>='A'&&c<='Z')m[v[0]+i]=c+32;
        }
        return 1;
    }
    for(unsigned i=0;i<n;i++) {
        cell c=s[i];
        if((c>='0'&&c<='9')||(c>='a'&&c<='z')||(c>='A'&&c<='Z'))continue;
        if(!c||c>127||!strchr("!#$%&'*+-.^_\x60|~",(int)c)) {
            v[0]=0;
            return 1;
        }
    }
    v[0]=n!=0;
    return 1;
}

static int format17(cell *m,cell *v) {
    bool negative=(int64_t)v[0]<0;
    cell x=negative?0-v[0]:v[0],buf[20];
    unsigned i=20;
    do {buf[--i]='0'+x%10;x/=10;}while(x);
    if(negative)buf[--i]='-';
    return str15(m,v,buf+i,20-i,NULL,0);
}
