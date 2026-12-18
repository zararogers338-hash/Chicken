/* Scoped list reservation and typed record construction. No collection,
 * borrowed native pointer or suspended guest call inside a transaction. */
__attribute__((used)) static const char alloc2911_abi[]="KUN2911_ALLOC_V1";

static int reserve_list(cell *m,cell *v,bool gen) {
    struct kfc_arena a;
    cell q=v[0], count=v[1];
    if (!kfc_open(&a,m) || a.young!=gen || !count || count>=KFC_LENGTH_LIMIT ||
        !kfc_live(m,q,KFC_RECORD) || m[q]!=2 || m[q-3]!=1 || m[q-2]) return 0;
    cell src=m[q+1], used=m[q+2];
    if (!kfc_live(m,src,KFC_SCALAR) || m[src-3] || m[src-2] || used>m[src]) return 0;
    unsigned capacity=(unsigned)m[src], want=(unsigned)(used+count);
    if (capacity<8 || (capacity&(capacity-1)) || want<=capacity) return 0;
    unsigned steps=0, all=0;
    while (capacity<want) {
        capacity*=2;
        if (capacity>=KFC_LENGTH_LIMIT) return 0;
        steps++;
        all+=capacity+KFC_HEADER_CELLS;
    }
    /* Do not preempt a possible heap exhaustion or a user step boundary.
     * Reserve only a single final backing array. The public B-29 list
     * interface has no borrowable or observable backing store. */
    cell budget=kfc_budget(m,a.young);
    if (all>=kfc_limit(m)-m[KFC_FRONTIER] || m[KFC_SINCE_GC]>=budget ||
        steps>budget-m[KFC_SINCE_GC]) return 0;
    unsigned need=capacity+KFC_HEADER_CELLS;
    if (!kfc_reserve(&a,1,capacity)) {
        /* The same contiguous tail may be loaned up to the nursery cap.
         * No interior, budget-triggered or partially validated extension. */
        if (!gen || kun298_cards.reserved_end || kun298_cards.top!=m[KFC_FRONTIER] ||
            kun298_cards.top+need-kun298_cards.base>KFC_NURSERY_MAX ||
            !kfc_reserve(&a,1,0)) return 0;
        kun298_cards.limit=kun298_cards.top+need;
    }
    /* Seal a nursery-sized array at the end of its current region. This
     * avoids stranding half of the next large backing array at a boundary. */
    if (gen && need>=KFC_NURSERY_CELLS) {
        kun298_cards.limit=kun298_cards.top+need;
        kun298_cards.sealed=true;
    }
    unsigned p=kfc_alloc(&a,capacity,KFC_SCALAR,0);
    if (used) memcpy(m+p+1,m+src+1,used*sizeof(cell));
    /* The fused loop writes all slots through want before any safepoint.
     * Keep the unused suffix zero even on reclaimed pages. */
    if (m[KFC_HIGH]>p+1+want)
        memset(m+p+1+want,0,(capacity-want)*sizeof(cell));
    kfc_publish(&a);
    m[q+1]=p;
    kfc_barrier(m,q+1,p);
    return 1;
}

static int make_record(cell *m,cell *v,bool gen) {
    struct kfc_arena a;
    cell n=v[0],mask=v[1];
    if (!n || n>16 || mask>>n || !kfc_open(&a,m) || a.young!=gen ||
        m[KFC_HIGH]<KFC_FIRST_BLOCK || !kfc_reserve(&a,1,(unsigned)n)) return 0;
    unsigned p=kfc_alloc(&a,(unsigned)n,KFC_RECORD,(unsigned)mask);
    memcpy(m+p+1,v+2,n*sizeof(cell));
    kfc_publish(&a);
    /* Restore the roots that the checked per-field sequence held. No
     * pointer is published to an older block during construction. */
    unsigned index=(unsigned)m[KFC_ROOTS];
    m[KFC_ROOT_BASE+index++]=m[KFC_HOLD]=p;
    for (cell bits=mask;bits;bits&=bits-1) {
        cell ptr=m[p+1+__builtin_ctzll(bits)];
        if (ptr>=KFC_FIRST_BLOCK) m[KFC_ROOT_BASE+index++]=m[KFC_HOLD]=ptr;
    }
    m[KFC_ROOTS]=index;
    m[3]=n-1; m[4]=n; m[5]=m[p+n];
    v[0]=p;
    return 1;
}

/* Private CHN3 record plans. No guest value is interpreted as a host pointer.
 * A flat, bounded request describes records in original allocation order;
 * edge words refer to new records or to an already-evaluated argument.
 * Validate everything before reserving. A refused reservation has no
 * allocations and falls through to the normal, collecting constructor. */
__attribute__((used)) static const char records2915_abi[]="KUN2915_RECORDS_V1";
enum { R15_BLOCKS=255, R15_WORDS=960, R15_ARGS=16 };
/* A descriptor in CHN3 text is immutable. Never cache a raw host address:
 * the same provider also serves fresh standalone C fixtures. Reuse a
 * validation only after an exact, bounded byte comparison. */
__attribute__((used)) static const char readonly2916_abi[]="KUN2916_TABLE_V1";
/* A repeatedly verified constant layout can be materialized in one
 * contiguous nursery reservation. No guest address survives a transaction:
 * references in this image are offsets, patched only in the new objects. */
enum { HOT_IMAGE=R15_WORDS+R15_BLOCKS*(KFC_HEADER_CELLS-1) };
struct record_image {
    cell descriptor[R15_WORDS+4], cells[HOT_IMAGE];
    unsigned short fixups[R15_WORDS],starts[R15_BLOCKS];
    unsigned fixcount,heat;
};
static struct record_image layouts[8];

static void build_image(struct record_image *plan,const cell *data,unsigned count) {
    unsigned pos=0,at=0;
    plan->fixcount=0;
    for (unsigned i=0;i<count;i++) {
        unsigned hdr=(unsigned)data[pos++],n=hdr&255;
        plan->starts[i]=(unsigned short)(at+KFC_LENGTH_OFFSET_IN_CELLS);
        plan->cells[at++]=KFC_HEADER_CELLS+n;
        plan->cells[at++]=KFC_RECORD;
        plan->cells[at++]=hdr>>8;
        plan->cells[at++]=0;
        plan->cells[at++]=0;
        plan->cells[at++]=n;
        for (unsigned k=0;k<n;k++) {
            cell value=data[pos++];
            if (value>>32) plan->fixups[plan->fixcount++]=(unsigned short)at;
            plan->cells[at++]=(unsigned)value;
        }
    }
    for (unsigned i=0;i<plan->fixcount;i++) {
        unsigned k=plan->fixups[i];
        plan->cells[k]=plan->starts[plan->cells[k]];
    }
}

static int materialize(struct kfc_arena *a,struct record_image *plan,unsigned count,unsigned words) {
    unsigned size=words+count*(KFC_HEADER_CELLS-1),base=a->next;
    cell *m=a->m;
    memcpy(m+base,plan->cells,size*sizeof(cell));
    for (unsigned i=0;i<plan->fixcount;i++) m[base+plan->fixups[i]]+=base;
    for (unsigned i=0;i<count;i++) {
        unsigned bit=base+plan->starts[i]-KFC_EMPTY_STRING;
        m[KFC_BITMAP+(bit>>6)]|=UINT64_C(1)<<(bit&63);
    }
    a->next+=size;
    a->used=count;
    m[KFC_CELLS]+=size;
    kfc_publish(a);
    unsigned root=base+KFC_LENGTH_OFFSET_IN_CELLS,width=(unsigned)m[root];
    m[KFC_HOLD]=root;
    m[3]=width-1;m[4]=width;m[5]=m[root+width];
    /* Bit 30 is an out-of-band success tag, not part of a guest address. */
    return (int)(root|(1u<<30));
}

static int apply_records(cell *m,cell *v,bool gen,bool readonly,bool adaptive) {
    struct kfc_arena a;
    if (!v || v[0]!=0x52454331 || !kfc_open(&a,m) || a.young!=gen ||
        !v[1] || v[1]>R15_BLOCKS || v[2]>R15_WORDS || v[3]>R15_ARGS) return 0;
    const unsigned count=(unsigned)v[1], words=(unsigned)v[2], argc=(unsigned)v[3];
    const cell *data=v+4, *args=data+words;
    if (words<2*count || (readonly && argc) ||
        m[KFC_ROOTS]+words+count>=KFC_ROOT_LIMIT) return 0;
    struct record_image *plan=&layouts[(words+3*count+(count>>3)+(count>>6))&7];
    cell *saved=plan->descriptor;
    size_t bytes=(words+4)*sizeof(cell);
    unsigned pos=0;
    bool cached=readonly && !memcmp(v,saved,bytes);
    if (cached) pos=words;
    else for (unsigned i=0;i<count;i++) {
        if (pos>=words) return 0;
        cell hdr=data[pos++];
        unsigned len=hdr&255;
        if (!len || len>16 || (hdr>>(len+8)) || pos+len>words) return 0;
        for (unsigned k=0;k<len;k++) {
            cell field=data[pos++];
            unsigned tag=field>>32, index=(unsigned)field;
            if (tag==0) {
                if (hdr&(256u<<k)) return 0;
            } else if (tag==1) {
                if (!(hdr&(256u<<k)) || index<=i || index>=count) return 0;
            } else if (tag!=2 || index>=argc) return 0;
        }
    }
    if (pos!=words || !kfc_reserve(&a,count,words-count)) return 0;
    if (readonly && !cached) {
        memcpy(saved,v,bytes);
        plan->heat=0;
    }
    if (adaptive && readonly && a.young && !a.split && !a.prior) {
        if (plan->heat<8 && ++plan->heat==8) build_image(plan,data,count);
        if (plan->heat==8) return materialize(&a,plan,count,words);
    }
    unsigned refs[R15_BLOCKS];
    pos=0;
    for (unsigned i=0;i<count;i++) {
        cell hdr=data[pos++];
        refs[i]=kfc_alloc(&a,hdr&255,KFC_RECORD,(unsigned)(hdr>>8));
        pos+=hdr&255;
    }
    pos=0;
    for (unsigned i=0;i<count;i++) {
        unsigned n=data[pos++]&255;
        for (unsigned k=1;k<=n;k++) {
            cell f=data[pos++];
            unsigned index=(unsigned)f;
            m[refs[i]+k]=f>>32==1 ? refs[index] : f>>32==2 ? args[index] : f;
        }
    }
    kfc_publish(&a);
    /* The elided constructor returns after gc_reset. The caller executes its
     * own hold as usual, before any subsequent safepoint. */
    unsigned root=refs[0], width=(unsigned)m[root];
    m[KFC_HOLD]=root;
    m[3]=width-1; m[4]=width; m[5]=m[root+width];
    if (readonly) return (int)root;
    v[0]=root;
    return 1;
}
static int make_records(cell *m,cell *v,bool gen) {
    return apply_records(m,v,gen,false,false);
}

/* Preview 17. A synchronous transaction around one verified non-allocating
 * chain. All guest arguments are values, never native addresses. */
__attribute__((used)) static const char call_graph_abi[]="KUN2917_GRAPH_V1";
enum { HOT_KEYS=1024, HOT_WORDS=262144, HOT_ARGS=12, HOT_THRESHOLD=8 };
struct hot_count { unsigned key; unsigned char heat,cooldown; };
static struct hot_count hot_counts[HOT_KEYS];
static struct hot_checkpoint {
    cell data[HOT_WORDS];
    unsigned key, count;
    const cell *owner;
    cell epoch;
    struct {unsigned first, length;} span[HOT_ARGS];
} checkpoint;

static int hot_begin(cell *m,cell *v,bool lean) {
    if (!v || !v[0] || !v[3] || v[3]>HOT_ARGS ||
        v[1]>>v[3] || (v[2]&~v[1]) || (lean && v[2])) return 0;
    unsigned key=(unsigned)v[0];
    if (!key || key>262144 || (v[0]>>32)>(lean?1u:0u)) return 0;
    struct hot_count *entry=&hot_counts[key%HOT_KEYS];
    if (lean && (v[0]>>32)) {
        if (entry->key==key) entry->cooldown=64;
        return 1;
    }
    if (entry->key!=key) *entry=(struct hot_count){.key=key};
    if (entry->cooldown) { entry->cooldown--; return 0; }
    if (entry->heat<HOT_THRESHOLD && ++entry->heat<HOT_THRESHOLD) return 0;
    /* Each array argument must really be scalar-element storage. The
     * compiler tracks reference positions and writes through private calls. */
    if (m[KFC_FRONTIER]>=kfc_limit(m) || m[0]<KFC_FIRST_FRAME ||
        m[KFC_ROOTS]>KFC_ROOT_LIMIT-16384) return 0;
    unsigned needed=0,count=0;
    for (cell bits=v[1];bits;bits&=bits-1) {
        unsigned slot=(unsigned)__builtin_ctzll(bits);
        cell p=v[4+slot];
        if (!kfc_live(m,p,KFC_SCALAR) || m[p-3] || m[p-2]) {
            entry->cooldown=64;
            return 0;
        }
        if (!(v[2]&(UINT64_C(1)<<slot))) continue;
        unsigned j=0;
        while (j<count && checkpoint.span[j].first!=p+1) ++j;
        if (j<count) continue; /* Same backing store, restore it only once. */
        if (m[p]>HOT_WORDS-needed) {
            entry->cooldown=64;
            return 0;
        }
        checkpoint.span[count].first=(unsigned)p+1;
        checkpoint.span[count++].length=(unsigned)m[p];
        needed+=(unsigned)m[p];
    }
    /* Read-only helpers and self-restoring kernels need neither an
     * active checkpoint nor the subsequent commit dispatch. */
    if (lean) return 1;
    checkpoint.count=count;
    checkpoint.key=key;
    checkpoint.owner=m;
    checkpoint.epoch=m[KFC_CYCLES];
    unsigned at=0;
    for (unsigned i=0;i<count;i++) {
        unsigned n=checkpoint.span[i].length;
        memcpy(checkpoint.data+at,m+checkpoint.span[i].first,n*sizeof(cell));
        at+=n;
    }
    return 1;
}

static int hot_finish(cell *m,cell *v,bool restore) {
    if (!v || !checkpoint.key || checkpoint.key!=v[0] ||
        m!=checkpoint.owner || m[KFC_CYCLES]!=checkpoint.epoch) return 0;
    checkpoint.owner=NULL;
    if (!restore) { checkpoint.key=0; return 1; }
    unsigned at=0;
    for (unsigned i=0;i<checkpoint.count;i++) {
        unsigned n=checkpoint.span[i].length;
        memcpy(m+checkpoint.span[i].first,checkpoint.data+at,n*sizeof(cell));
        at+=n;
    }
    hot_counts[checkpoint.key%HOT_KEYS].cooldown=64;
    checkpoint.key=0;
    return 1;
}

/* Scoped records are never exposed to the mutator. This gate lends only
 * the unused end of an initialized contiguous nursery. The generated code
 * copies an immutable compact image, observes it without allocating or
 * calling guest code and returns a scalar. No root or heap frontier moves.
 * Track touched words so later allocations always clear reclaimed bytes. */
__attribute__((used)) static const char scoped2918[]="KUN2918_SCOPE_V1";
static int scoped_tail(cell *m,cell *request) {
    struct kfc_arena a;
    if (!request || !request[0] || request[0]>262144 ||
        !request[1] || request[1]>8192 || request[2]>32768 ||
        request[2]<2*request[1] || !kfc_open(&a,m) || !a.young ||
        m[KFC_STEP] || m[KFC_CH_LIVE] || m[KFC_CH_MARKS] ||
        kun298_cards.reserved_end || kun298_cards.sealed ||
        kun298_cards.top!=m[KFC_FRONTIER] || m[KFC_HIGH]<m[KFC_FRONTIER]) return 0;
    unsigned end=kfc_limit(m);
    cell full=request[2]+request[1]*(KFC_HEADER_CELLS-1);
    if (m[KFC_FRONTIER]>=end || full>=end-m[KFC_FRONTIER]) return 0;
    static struct hot_count scoped[HOT_KEYS];
    unsigned key=(unsigned)request[0];
    struct hot_count *entry=&scoped[key%HOT_KEYS];
    if (entry->key!=key) *entry=(struct hot_count){.key=key};
    if (entry->heat<HOT_THRESHOLD && ++entry->heat<HOT_THRESHOLD) return 0;
    cell high=m[KFC_FRONTIER]+request[2];
    if (m[KFC_HIGH]<high) m[KFC_HIGH]=high;
    return (int)m[KFC_FRONTIER];
}
