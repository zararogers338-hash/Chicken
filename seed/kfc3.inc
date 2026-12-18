/* KFC 3.0, nonmoving generations for one verified CHN3 VM per process.
 * The nursery has its own base, bump cursor and hard reservation limit.
 * Survivors are promoted in place. A major sweep can lend a reclaimed run.
 * Only a separate pressure safepoint in kfc_slide.inc can relocate blocks. */
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <stddef.h>

__attribute__((used)) static const char gen_capability[]="KFC298_CARDS_V2";
_Static_assert(offsetof(struct kfc_region,dirty)==16 && KFC_CARD_SHIFT==6,
               "CHN3 post-store barrier layout");
/* CHN3 computes these offsets solely for the capability-gated fast path. */
#define KFC16_OWNER (16+(KFC_HEAP_END-KFC_EMPTY_STRING)/512)
_Static_assert(offsetof(struct kfc_region,owner)==KFC16_OWNER &&
               offsetof(struct kfc_region,epoch)==KFC16_OWNER+8 &&
               offsetof(struct kfc_region,top)==KFC16_OWNER+16 &&
               offsetof(struct kfc_region,frontier)==KFC16_OWNER+20 &&
               offsetof(struct kfc_region,blocks)==KFC16_OWNER+24 &&
               offsetof(struct kfc_region,reserved_end)==KFC16_OWNER+28 &&
               offsetof(struct kfc_region,object_budget)==KFC16_OWNER+32 &&
               offsetof(struct kfc_region,sealed)==KFC16_OWNER+36 &&
               KFC_HEADER_CELLS==6 && KFC_LENGTH_OFFSET_IN_CELLS==5,
               "CHN3 nursery offsets");
#undef KFC16_OWNER
_Alignas(64) struct kfc_region kun298_cards;
#define REGION kun298_cards
__attribute__((used)) static const char generation2916[]="KUN2916_GC_V1";
enum { GEN_MAX_MINORS=7, GEN_WORK=8192, GEN_WIDE_WORK=262144, GEN_WIDE_FLAG=16384 };
static struct {
    /* Exact pointer-field bitmap, populated at promotion and rebuilt after
     * a full sweep. Integers that look like guest addresses aren't roots. */
    uint64_t refs[KFC_CARDS];
    unsigned old, cells, streak, largest;
    unsigned target, average, streak_low, survival, adjustments;
    bool adaptive, feedback, wide;
    unsigned ref_words;
    /* The full-heap mark shares this non-recursive, lazily paged worklist
     * with minor collections. The latter retain their original capacity. */
    unsigned live[GEN_WIDE_WORK];
} gen;

struct census { unsigned n,cards,fields,edges,young,capacity,moved,pending; bool full; };

#include "kfc_feedback.inc"
#include "kfc_policy12.inc"

static void report_cycle(const kfc_cell *m,const char *what,unsigned old,
                         unsigned promoted,unsigned reclaimed,const struct census *c) {
    char line[640];
    int n=snprintf(line,sizeof line,
        "KFC3 %s cycle=%llu old=%u promoted=%u reclaimed=%u survivors=%llu cross=%u"
        " dirty=%u fields=%u nursery_cells=%u capacity=%u interior=%u target=%u survival=%u changes=%u moved=%u"
        " feedback=%u pause_ns=%llu total_ns=%llu max_ns=%llu mutator_ns=%llu rate_mib_s=%u"
        " minor_ns=%u major_ns=%u minor_limit=%u backoffs=%u"
        " policy_v12=%u budget=%u raises=%u cuts=%u extensions=%u batch_extensions=%u dense_sorts=%u"
        " wide_gc=%u heap_cells=%llu peak_cells=%llu\n",
        what,(unsigned long long)(m[KFC_CYCLES]+c->pending),old,promoted,reclaimed,
        (unsigned long long)(old+promoted),c->edges,c->cards,c->fields,c->young,
        c->capacity,REGION.reserved_end!=0,gen.target,gen.survival,gen.adjustments,c->moved,
        (unsigned)gen.feedback,(unsigned long long)sample.pause,(unsigned long long)sample.total,
        (unsigned long long)sample.maximum,(unsigned long long)sample.mutator,sample.rate,
        sample.minor_ns,sample.major_ns,minor_limit(),sample.rebudget,
        (unsigned)policy.enabled,(unsigned)kfc_budget(m,true),policy.raises,policy.cuts,
        policy.extensions,policy.batches,policy.dense,(unsigned)gen.wide,(unsigned long long)m[KFC_CELLS],
        (unsigned long long)m[KFC_PEAK]);
    if (n>0 && (size_t)n<sizeof line) {
        ssize_t ignored=write(STDERR_FILENO,line,(size_t)n);
        (void)ignored;
        sample.resume=gc_clock(true);
    }
}

static void open_nursery(kfc_cell *m, unsigned base, unsigned streak, unsigned pending) {
    if (!gen.target || REGION.owner!=m || !gen.adaptive) gen.target=KFC_NURSERY_CELLS;
    REGION.owner=m;
    REGION.epoch=m[KFC_CYCLES]+pending;
    REGION.base=REGION.top=base;
    REGION.sealed=false;
    REGION.frontier=(unsigned)m[KFC_FRONTIER];
    if (!streak) REGION.reserved_end=0;
    unsigned room=REGION.reserved_end ? REGION.reserved_end-KFC_HEADER_CELLS-base :
                                        kfc_limit(m)-1-base;
    REGION.limit=base+(room<gen.target?room:gen.target);
    REGION.blocks=gen.old=(unsigned)m[KFC_BLOCKS];
    gen.cells=(unsigned)m[KFC_CELLS];
    gen.streak=streak;
    /* Clear exactly the prefix that can be read during this epoch. A
     * following epoch clears its expanded prefix before any new stores. */
    size_t words=(REGION.frontier-KFC_EMPTY_STRING+4095u)>>12;
    memset(REGION.dirty,0,words*sizeof REGION.dirty[0]);
}

/* Mark only slots known to contain references. This happens ONCE when the
 * object first becomes old, not on each pointer store or minor collection. */
static void remember(const kfc_cell *m,unsigned p) {
    unsigned low=p+1-KFC_EMPTY_STRING;
    if (m[p-4]==KFC_REFS || (m[p-4]==KFC_RECORD && m[p-3])) {
        unsigned hi=(low+(unsigned)m[p]+63u)>>6;
        if (hi>gen.ref_words) gen.ref_words=hi;
    }
    if (m[p-4]==KFC_REFS) {
        unsigned left=(unsigned)m[p];
        while (left) {
            unsigned n=64-(low&63);
            if (n>left) n=left;
            gen.refs[low>>6]|=(UINT64_MAX>>(64-n))<<(low&63);
            left-=n; low+=n;
        }
    } else if (m[p-4]==KFC_RECORD) {
        for (uint64_t mask=m[p-3];mask;mask&=mask-1) {
            unsigned pos=low+(unsigned)__builtin_ctzll(mask);
            gen.refs[pos>>6]|=UINT64_C(1)<<(pos&63);
        }
    }
}

static bool supported_block(const kfc_cell *m,unsigned p) {
    return m[p-4]>=KFC_SCALAR && m[p-4]<=KFC_RECORD && !m[p-2] &&
        (m[p-4]!=KFC_RECORD || m[p]>=64 || !(m[p-3]>>m[p]));
}

/* Only the canonical major collection is permitted to inspect the entire
 * physical layout. If an untyped/Chicken handle is present, keep the
 * original collector until a compatible major snapshot becomes available. */
static void forget_fields(void) {
    memset(gen.refs,0,gen.ref_words*sizeof gen.refs[0]);
    gen.ref_words=0;
}

static bool reindex(kfc_cell *m) {
    unsigned count=0,cells=0;
    gen.largest=0;
    forget_fields();
    for (unsigned h=KFC_FIRST_BLOCK;h<m[KFC_FRONTIER];h+=(unsigned)m[h]) {
        if (!m[h+1]) {
            if (m[h]>gen.largest) gen.largest=(unsigned)m[h];
            continue;
        }
        unsigned p=h+KFC_LENGTH_OFFSET_IN_CELLS;
        if (!supported_block(m,p) || !kfc_live(m,p,m[p-4])) return false;
        remember(m,p);
        count++;
        cells+=(unsigned)m[h];
    }
    return count==m[KFC_BLOCKS] && cells==m[KFC_CELLS];
}

/* Old references terminate traversal. Young marks use the ordinary mark
 * cell while the world is stopped; rollback touches only the visited set. */
static inline bool visit(kfc_cell *m,struct census *c,kfc_cell ptr) {
    if (!ptr || ptr==KFC_EMPTY_STRING) return true;
    if (ptr<KFC_FIRST_BLOCK+KFC_LENGTH_OFFSET_IN_CELLS || ptr>=REGION.frontier ||
        !kfc_live(m,ptr,m[ptr-4])) return false;
    if (m[ptr-1]) return true;
    if (!c->full) {
        if (ptr<REGION.base || ptr>=REGION.top) return true;
        if (ptr<REGION.base+KFC_LENGTH_OFFSET_IN_CELLS) return false;
    }
    if (c->n>=(c->full?GEN_WIDE_WORK:GEN_WORK) || !supported_block(m,(unsigned)ptr)) return false;
    gen.live[c->n++]=(unsigned)ptr;
    m[ptr-1]=1;
    return true;
}

static bool graph_roots(kfc_cell *m,struct census *c,kfc_cell protect) {
    unsigned base=(unsigned)REGION.base;
    unsigned words=((REGION.reserved_end ? REGION.frontier : base)-KFC_EMPTY_STRING+4095)>>12;
    for (unsigned j=0;!c->full && j<words;j++) {
        for (uint64_t set=REGION.dirty[j];set;set&=set-1) {
            unsigned card=(j<<6)+(unsigned)__builtin_ctzll(set);
            ++c->cards;
            for (uint64_t mask=gen.refs[card];mask;mask&=mask-1) {
                unsigned addr=KFC_EMPTY_STRING+(card<<6)+(unsigned)__builtin_ctzll(mask);
                ++c->fields;
                if (!visit(m,c,m[addr])) return false;
            }
        }
    }
    c->edges=c->n;
    unsigned frame=(unsigned)m[0];
    while (frame!=KFC_FRAME_BASE) {
        if (frame<KFC_FIRST_FRAME || frame>=KFC_MARK_LIMIT || m[frame]>=frame ||
            m[frame+KFC_LOCAL_MASK]>>63 || m[frame+KFC_LOCAL_MASK-1]) return false;
        for (uint64_t mask=m[frame+KFC_LOCAL_MASK];mask;mask&=mask-1) {
            unsigned slot=(unsigned)__builtin_ctzll(mask)+1;
            if (!visit(m,c,m[frame+slot])) return false;
        }
        frame=(unsigned)m[frame];
    }
    for (unsigned j=0;j<m[KFC_ROOTS];j++)
        if (!visit(m,c,m[KFC_ROOT_BASE+j])) return false;
    if (!visit(m,c,protect)) return false;
    for (unsigned j=0;j<c->n;j++) {
        unsigned p=gen.live[j];
        if (m[p-4]==KFC_REFS) {
            for (unsigned k=1;k<=m[p];k++) if (!visit(m,c,m[p+k])) return false;
        } else if (m[p-4]==KFC_RECORD) {
            for (uint64_t mask=m[p-3];mask;mask&=mask-1) {
                unsigned k=(unsigned)__builtin_ctzll(mask)+1;
                if (!visit(m,c,m[p+k])) return false;
            }
        }
    }
    return true;
}

static int by_address(const void *a,const void *b) {
    return (int)*(const unsigned *)a-(int)*(const unsigned *)b;
}

/* Clear only start bits in [base,top). Old and new generations can share
 * one bitmap word. Never zero an old bit or touch an out-of-range word. */
static void retire(kfc_cell *m,unsigned base,unsigned top) {
    if (base==top) return;
    unsigned lo=base-KFC_EMPTY_STRING,hi=top-KFC_EMPTY_STRING;
    unsigned first=lo>>6, last=(hi-1)>>6;
    uint64_t *bits=m+KFC_BITMAP;
    uint64_t keep=bits[first]&((UINT64_C(1)<<(lo&63))-1);
    uint64_t above=(hi&63) ? bits[last]&(UINT64_MAX<<(hi&63)) : 0;
    bits[first]=keep;
    if (last>first) memset(bits+first+1,0,(last-first)*sizeof *bits);
    bits[last]|=above;
}

/* The work queue is already deduplicated. For dense promotions, sort by
 * walking a nursery-relative bitset; do not examine dead blocks or mutate
 * the guest bitmap before the entire mark phase succeeds. */
static void order_promotions(const struct census *c) {
    if (c->n<2) return;
    if (!policy.enabled || c->n<32 || c->young>KFC_NURSERY_MAX ||
        c->young>128*c->n) {
        qsort(gen.live,c->n,sizeof *gen.live,by_address);
        return;
    }
    static uint64_t bitmap[(KFC_NURSERY_MAX+63)/64];
    unsigned words=(c->young+63)/64, base=(unsigned)REGION.base;
    memset(bitmap,0,words*sizeof *bitmap);
    for (unsigned i=0;i<c->n;i++) {
        unsigned bit=gen.live[i]-base;
        bitmap[bit>>6]|=UINT64_C(1)<<(bit&63);
    }
    unsigned pos=0;
    for (unsigned j=0;j<words;j++) {
        for (uint64_t w=bitmap[j];w;w&=w-1)
            gen.live[pos++]=base+(j<<6)+(unsigned)__builtin_ctzll(w);
    }
    ++policy.dense;
}

static bool minor(struct kfc_arena *a,kfc_cell protect,bool verbose) {
    kfc_cell *m=a->m;
    if (!kfc_young(m) || gen.streak>=minor_limit() ||
        m[0]<KFC_FIRST_FRAME || m[KFC_CH_LIVE] || m[KFC_CH_MARKS] ||
        m[KFC_HIGH]<REGION.frontier || m[KFC_HIGH]>=KFC_HEAP_END ||
        m[KFC_CELLS]!=gen.cells+REGION.top-REGION.base) return false;
    uint64_t started=gc_clock(gen.feedback || verbose);
    struct census c={.young=REGION.top-(unsigned)REGION.base,
                     .capacity=(unsigned)(REGION.limit-REGION.base)};
    if (!graph_roots(m,&c,protect)) {
        while (c.n) m[gen.live[--c.n]-1]=0;
        return false;
    }
    order_promotions(&c);
    unsigned keep=(unsigned)REGION.base, old=gen.old;
    unsigned reclaimed=REGION.blocks-old-c.n,old_cells=gen.cells;
    retire(m,keep,REGION.top);
    /* Seal the occupied prefix as old. Holes between survivors join old
     * bins; the unused suffix is returned in O(1) by resetting the cursor.
     * No traversal of dead nursery objects or clean old payloads. */
    for (unsigned j=0;j<c.n;j++) {
        unsigned p=gen.live[j], h=p-KFC_LENGTH_OFFSET_IN_CELLS;
        if (h>keep) insert_free(a,keep,h-keep);
        m[p-1]=0;
        unsigned bit=p-KFC_EMPTY_STRING;
        m[KFC_BITMAP+(bit>>6)]|=UINT64_C(1)<<(bit&63);
        keep=h+(unsigned)m[h];
        gen.cells+=(unsigned)m[h];
        remember(m,p);
    }
    if (REGION.reserved_end) kfc_suffix(m,keep);
    else m[KFC_FRONTIER]=keep;
    a->next=(unsigned)m[KFC_FRONTIER];
    m[KFC_BLOCKS]=old+c.n;
    m[KFC_CELLS]=gen.cells;
    m[KFC_SWEPT]+=reclaimed;
    m[KFC_SINCE_GC]=0;
    m[KFC_CYCLES]++;
    m[KFC_AUTOS]++;
    m[KFC_CH_POLL]=KFC_CH_MIN_POLL;
    gc_finish(started,c.young,false);
    adapt(c.young,gen.cells-old_cells,c.capacity);
    policy_after_minor(m,c.young,reclaimed+c.n);
    open_nursery(m,keep,gen.streak+1,0);
    a->young=true;
    if (verbose) report_cycle(m,"minor",old,c.n,reclaimed,&c);
    return true;
}

/* Canonical gc_alloc resumes inside the old allocation routine after a
 * full sweep. Its first allocation can therefore occupy an old hole. Only
 * rebase after verifying the *entire* layout and the matching epoch. */
static bool accounted_for(kfc_cell *m, unsigned need) {
    if (m[KFC_HIGH]<m[KFC_FRONTIER] || m[KFC_HIGH]>=KFC_HEAP_END ||
        m[KFC_LAST_BIN]>KFC_BIN_HEAD+KFC_MAX_BIN ||
        (m[KFC_LAST_BIN] && m[KFC_LAST_BIN]<KFC_BIN_FIRST)) return false;
    unsigned blocks=0,cells=0,holes=0;
    for (unsigned h=KFC_FIRST_BLOCK;h<m[KFC_FRONTIER];h+=(unsigned)m[h]) {
        if (m[KFC_FRONTIER]-h<KFC_HEADER_CELLS || m[h]<KFC_HEADER_CELLS ||
            m[h]>m[KFC_FRONTIER]-h) return false;
        if (!m[h+1]) {
            /* A known, contiguous gap can satisfy the request without
             * forwarding. The ordinary full-layout check passes need=0. */
            if (need && m[h]>=need) return false;
            ++holes;
            continue;
        }
        unsigned p=h+KFC_LENGTH_OFFSET_IN_CELLS;
        if (m[p-1] || !supported_block(m,p) || !kfc_live(m,p,m[p-4])) return false;
        ++blocks; cells+=(unsigned)m[h];
    }
    return blocks==m[KFC_BLOCKS] && cells==m[KFC_CELLS] && holes==m[KFC_FREE]+(REGION.owner==m && REGION.reserved_end!=0);
}

static bool accounted(kfc_cell *m) { return accounted_for(m,0); }

/* The full sweep just validated and coalesced all free spans. If the
 * tail is nearly exhausted, take one whole nursery from a large old hole.
 * The six-cell suffix header makes every intermediate layout walkable.
 * Existing old objects can now live on either side of the nursery. */
static void lend_gap(struct kfc_arena *a) {
    if (kfc_limit(a->m)-1-REGION.top>=KFC_NURSERY_CELLS || !a->large) return;
    /* With at least a nursery of old live data, preserve the old bins
     * for large requests. Count all live blocks, including split arrays:
     * a single promoted word in this run could prevent a contiguous fit. */
    if (gen.cells>=KFC_NURSERY_CELLS) return;
    unsigned n=KFC_NURSERY_CELLS+KFC_HEADER_CELLS;
    /* The heap can contain several medium free runs but no full-sized
     * window. Prefer a smaller contiguous run over a pinned short tail. */
    if (n>gen.largest) n=gen.largest;
    if (n<512 || n-KFC_HEADER_CELLS<=kfc_limit(a->m)-1-REGION.top) return;
    unsigned span=n;
    unsigned base=kfc_acquire(a,n,&span);
    if (!base) return;
    REGION.base=REGION.top=base;
    unsigned room=n-KFC_HEADER_CELLS;
    REGION.limit=base+(room<gen.target?room:gen.target);
    REGION.reserved_end=base+span;
    kfc_suffix(a->m,base);
}

/* A periodic full collection in the verified, handle-free domain. The
 * native graph walk uses the same frame masks and temporary root protocol.
 * On an unsupported path undo every temporary mark before calling Feed. */
static bool periodic(struct kfc_arena *a,kfc_cell protect,bool verbose) {
    kfc_cell *m=a->m;
    uint64_t started=gc_clock(gen.feedback || verbose);
    unsigned young=REGION.top-(unsigned)REGION.base;
    if (m[KFC_CH_LIVE] || m[KFC_CH_MARKS] || m[0]<KFC_FIRST_FRAME ||
        !accounted(m)) return false;
    struct roots r={.n=0};
    struct census c={.full=true};
    unsigned old=0,before=REGION.blocks;
    if (gen.wide) {
        if (!graph_roots(m,&c,protect)) {
            while (c.n) m[gen.live[--c.n]-1]=0;
            return false;
        }
        if (verbose) for (unsigned k=0;k<c.n;k++)
            old+=(gen.live[k]<REGION.base || gen.live[k]>=REGION.top);
    } else {
        if (!trace(m,&r,protect)) {
            while (r.n) m[r.work[--r.n]-1]=0;
            return false;
        }
        if (verbose) for (unsigned k=0;k<r.n;k++)
            old+=(r.work[k]<REGION.base || r.work[k]>=REGION.top);
    }
    a->next=(unsigned)m[KFC_FRONTIER];
    a->small=a->large=0;
    sweep_validated(a);
    a->next=(unsigned)m[KFC_FRONTIER];
    unsigned live=(unsigned)m[KFC_BLOCKS];
    m[KFC_CYCLES]++; m[KFC_AUTOS]++;
    m[KFC_SINCE_GC]=0;
    m[KFC_CH_POLL]=KFC_CH_MIN_POLL;
    if (!reindex(m)) { REGION.base=0; return false; }
    open_nursery(m,a->next,0,0);
    lend_gap(a);
    gc_finish(started,young,true);
    if (verbose) report_cycle(m,"major",old,live-old,before-live,&(struct census){.young=young});
    a->small=a->large=a->prior=0;
    return true;
}
static bool young_alloc(struct kfc_arena *a,kfc_cell *v,bool resize,bool verbose) {
    kfc_cell *m=a->m;
    kfc_cell src=resize?v[0]:0, length=v[resize?1:0];
    if (length>=KFC_LENGTH_LIMIT) return false;
    unsigned kind,mask=0;
    if (resize) {
        if (!kfc_live(m,src,KFC_SCALAR) && !kfc_live(m,src,KFC_REFS)) return false;
        kind=(unsigned)m[src-4];
    } else {
        if (v[1]<KFC_SCALAR || v[1]>KFC_RECORD || v[2]>UINT32_MAX || v[3] ||
            (v[1]==KFC_RECORD && length<32 && (v[2]>>length))) return false;
        kind=(unsigned)v[1]; mask=(unsigned)v[2];
    }
    kfc_cell budget=kfc_budget(m,true);
    unsigned need=(unsigned)length+KFC_HEADER_CELLS;
    if (need>REGION.limit-REGION.top && m[KFC_SINCE_GC]<budget)
        (void)extend_region(a,need,false);
    if (!REGION.sealed && gen.adaptive && need>REGION.limit-REGION.top && m[KFC_SINCE_GC]<budget &&
        REGION.top>REGION.base && REGION.limit-REGION.base==gen.target &&
        gen.target<KFC_NURSERY_MAX && need<=gen.target && gen.survival<=60 && growth_ok()) {
        unsigned end=REGION.reserved_end ? REGION.reserved_end-KFC_HEADER_CELLS : kfc_limit(m)-1;
        unsigned goal=gen.target*2;
        if (end-REGION.base>=goal) {
            gen.target=goal; REGION.limit=REGION.base+goal;
            gen.streak_low=0; ++gen.adjustments;
        }
    }
    if (m[KFC_SINCE_GC]>=budget ||
            (need>REGION.limit-REGION.top && REGION.top>REGION.base)) {
        if (budget>KFC_HEAP_END) return false;
        if (gen.streak>=minor_limit()) {
            if (!periodic(a,src,verbose)) return false;
        } else if (!minor(a,src,verbose)) return false;
        if (need>REGION.limit-REGION.top) (void)extend_region(a,need,false);
    }
    if (need>REGION.limit-REGION.top && gen.streak && need<=KFC_NURSERY_CELLS &&
        !periodic(a,src,verbose)) return false;
    if (REGION.reserved_end && need>REGION.limit-REGION.top) {
        /* No partially used allocation can overlap the old generation.
         * Hand back the suffix before falling back on an oversized request. */
        if (REGION.top!=REGION.base) return false;
        insert_free(a,REGION.top,REGION.reserved_end-REGION.top);
        REGION.reserved_end=0;
        open_nursery(m,(unsigned)m[KFC_FRONTIER],gen.streak,0);
    }
    if (need>=kfc_limit(m)-REGION.top) return false;
    /* Oversize arrays use a dedicated, single-block region. Its boundary
     * forces a collection before starting the next ordinary nursery. */
    if (need>REGION.limit-REGION.top) {
        if (REGION.top!=REGION.base) return false;
        REGION.limit=REGION.top+need;
    }
    unsigned h=REGION.top, p=h+KFC_LENGTH_OFFSET_IN_CELLS;
    unsigned end=h+need;
    m[h]=need; m[h+1]=kind; m[h+2]=mask; m[h+3]=m[h+4]=0; m[p]=length;
    unsigned bit=p-KFC_EMPTY_STRING;
    m[KFC_BITMAP+(bit>>6)]|=UINT64_C(1)<<(bit&63);
    unsigned filled=0;
    if (resize) {
        filled=(unsigned)(m[src]<length?m[src]:length);
        memcpy(m+p+1,m+src+1,filled*sizeof *m);
    }
    /* Fresh tail pages are already zero. Retired pages can contain old
     * headers, payloads and links. Never expose any part of a prior word. */
    if (resize && kind==KFC_REFS) {
        for (unsigned j=filled;j<length;j++) m[p+1+j]=KFC_EMPTY_STRING;
    } else if (m[KFC_HIGH]>p+1+filled) {
        unsigned clear=(unsigned)(m[KFC_HIGH]-p-1);
        if (clear>length) clear=(unsigned)length;
        if (clear>filled) memset(m+p+1+filled,0,(clear-filled)*sizeof *m);
    }
    REGION.top=end;
    REGION.blocks++;
    if (REGION.reserved_end) kfc_suffix(m,end);
    else m[KFC_FRONTIER]=REGION.frontier=end;
    if (m[KFC_HIGH]<end) m[KFC_HIGH]=end;
    m[KFC_BLOCKS]++;
    m[KFC_CELLS]+=need;
    if (m[KFC_PEAK]<m[KFC_CELLS]) m[KFC_PEAK]=m[KFC_CELLS];
    m[KFC_SINCE_GC]++;
    v[0]=p;
    return true;
}

static int generational(struct kfc_arena *a,kfc_cell *v,unsigned op) {
    kfc_cell *m=a->m;
    bool verbose=(op&KFC_GEN_TRACE)!=0;
    bool dynamic=(op&KFC_GEN_ADAPT)!=0;
    bool feedback=dynamic && (op&KFC_GEN_FEEDBACK)!=0;
    bool current=feedback && (op&KFC_GEN_POLICY)!=0;
    bool wide=current && (op&GEN_WIDE_FLAG)!=0;
    if (REGION.owner!=m || gen.wide!=wide || gen.adaptive!=dynamic || gen.feedback!=feedback ||
        policy.enabled!=current || !gen.target ||
        (m[KFC_FRONTIER]==KFC_FIRST_BLOCK && !m[KFC_CYCLES] && !m[KFC_BLOCKS])) {
        policy_reset(current);
        gen.wide=wide;
        gen.adaptive=dynamic;
        gen.feedback=feedback;
        sample=(struct gc_samples){.resume=gc_clock(feedback || verbose)};
        gen.target=KFC_NURSERY_CELLS;
        gen.average=gen.streak_low=gen.survival=gen.adjustments=0;
    }
    op&=~(KFC_GEN_TRACE|KFC_GEN_ADAPT|KFC_GEN_FEEDBACK|KFC_GEN_POLICY|GEN_WIDE_FLAG);
    if (op==KFC_GEN_SWEEP) {
        /* Manual, periodic and pressure cycles all use the original full
         * marker. Rebuild the exact pointer map before trusting any cards. */
        unsigned before=(unsigned)m[KFC_BLOCKS],old=0;
        unsigned boundary=(REGION.owner==m && REGION.epoch==m[KFC_CYCLES])?
                          (unsigned)REGION.base:0;
        unsigned young=boundary ? REGION.top-boundary : 0;
        uint64_t started=gc_clock(feedback || verbose);
        if (!direct_sweep(a)) return 0;
        REGION.base=0;
        unsigned live=(unsigned)m[KFC_BLOCKS];
        if (verbose && boundary) {
            for (unsigned h=KFC_FIRST_BLOCK;h<m[KFC_FRONTIER];h+=(unsigned)m[h])
                old+=(m[h+1]!=0 && (h<boundary || h>=REGION.top));
        }
        if (reindex(m)) {
            open_nursery(m,(unsigned)m[KFC_FRONTIER],0,1);
            /* Feed may still need the largest hole to finish a pending
             * allocation. Defer lending it until a native periodic sweep. */
        }
        gc_finish(started,young,true);
        if (verbose) report_cycle(m,"major",old,live-old,before-live,&(struct census){.pending=1,.young=young});
        return 1;
    }
    if (op!=KFC_GEN_ALLOC && op!=KFC_GEN_RESIZE) return 0;
    if (!a->young && REGION.owner==m && REGION.base && !gen.streak &&
        REGION.epoch==m[KFC_CYCLES] && m[KFC_BLOCKS]>REGION.blocks &&
        m[KFC_BLOCKS]-REGION.blocks==m[KFC_SINCE_GC] && accounted(m)) {
        REGION.base=0;
        if (reindex(m)) {
            open_nursery(m,(unsigned)m[KFC_FRONTIER],0,0);
            a->young=true;
        }
    }
    if (!a->young) {
        if (op!=KFC_GEN_ALLOC || v[0]>=KFC_LENGTH_LIMIT || !v[1] || v[1]>KFC_RECORD ||
            v[2]>UINT32_MAX || v[3] || (v[1]==KFC_RECORD && v[0]<32 && v[2]>>v[0])) return 0;
        /* Bootstrap once. A foreign allocator or sweep can invalidate our
         * counts. Do not guess where young objects start after a mismatch. */
        if (m[KFC_FRONTIER]!=KFC_FIRST_BLOCK || m[KFC_BLOCKS] || m[KFC_FREE] ||
            m[KFC_CELLS] || m[KFC_SINCE_GC]) return 0;
        if (!m[KFC_HIGH]) {
            for (unsigned j=0;j<64;++j) m[KFC_POWERS+j]=UINT64_C(1)<<j;
            m[KFC_HIGH]=KFC_FIRST_BLOCK;
        }
        forget_fields();
        open_nursery(m,KFC_FIRST_BLOCK,0,0);
        a->young=true;
    }
    return young_alloc(a,v,op==KFC_GEN_RESIZE,verbose);
}
#undef REGION
