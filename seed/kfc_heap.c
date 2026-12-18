/* KFC fast allocator. The authoritative slow path is view/kfc-heap.feed.
 * Validate the arena and all candidate spans before the first mutation.
 * On refusal the original caller can run its ordinary checked path. */
#include "kfc_heap.h"
#include <string.h>
#include <stdlib.h>
#include <emmintrin.h>
#include "kfc_elastic.inc"

/* Only commit when every allocation in this call can complete without a
 * collection. Validate the existing free blocks once, then mirror the exact
 * class, split and head-rotation rules in view/kfc-heap.feed. A highly
 * fragmented kfc_arena uses the original allocator instead. */
static unsigned bin_for(unsigned span) {
    if (span<64) return span;
    unsigned shift=29u-(unsigned)__builtin_clz(span);
    unsigned bin=44u+4u*shift+(span>>shift);
    /* The final class spans all remaining sizes. Validate the actual span
     * before choosing the block, exactly as in the finer classes. */
    return bin>KFC_MAX_BIN ? KFC_MAX_BIN : bin;
}

/* Pack eight 64-bit bin heads to a mask without assuming a valid address.
 * Both halves of each pointer are included: signed saturation preserves zero
 * exactly, including for invalid or corrupt heads. SSE2 is baseline x86-64.
 * Only nonempty bins require scalar validation. */
static inline unsigned pending_bins(const kfc_cell *m) {
    const __m128i_u *p=(const __m128i_u *)m;
    __m128i a=_mm_packs_epi32(_mm_loadu_si128(p),_mm_loadu_si128(p+1));
    __m128i b=_mm_packs_epi32(_mm_loadu_si128(p+2),_mm_loadu_si128(p+3));
    __m128i bytes=_mm_packs_epi16(a,b);
    unsigned z=(unsigned)_mm_movemask_epi8(_mm_cmpeq_epi8(bytes,_mm_setzero_si128()));
    return ~(z & (z>>1)) & 0x5555;
}

/* A high-fragmentation heap requires a linear validation pass. Mark every
 * free cell, not only list heads, so forged partially overlapping spans
 * remain ineligible. Bitmap contents are valid only for this call. */
/* One synchronous guest, as for kun298_cards. The free-list preflight
 * finishes before JSON starts its independent validation pass. Only the
 * active words are cleared. Keep both 4 MiB bitmaps off the VM stack. */
static kfc_cell validation_words[(KFC_HEAP_END-KFC_EMPTY_STRING+63)/64];
static bool many_spans(struct kfc_arena *a) {
    const kfc_cell *m=a->m;
    kfc_cell *seen=validation_words;
    unsigned end=(unsigned)m[KFC_FRONTIER];
    memset(seen,0,((end-KFC_FIRST_BLOCK+63)/64)*sizeof *seen);
    unsigned remaining=(unsigned)m[KFC_FREE],last=(unsigned)m[KFC_LAST_BIN];
    for (unsigned idx=KFC_BIN_FIRST;idx<=last;idx++) {
        kfc_cell p=m[idx];
        if (!p) continue;
        unsigned bin=idx-KFC_BIN_HEAD;
        if (bin<64) a->small|=UINT64_C(1)<<bin;
        else a->large|=UINT64_C(1)<<(bin-64);
        do {
            if (!remaining-- || p<KFC_FIRST_BLOCK || p>end-KFC_HEADER_CELLS ||
                m[p]<KFC_HEADER_CELLS || m[p]>end-p || m[p+1] ||
                bin_for((unsigned)m[p])!=bin) return false;
            unsigned lo=(unsigned)p-KFC_FIRST_BLOCK;
            unsigned hi=lo+(unsigned)m[p]-1;
            unsigned word=lo>>6;
            kfc_cell mask=UINT64_MAX<<(lo&63);
            while (word<(hi>>6)) {
                if (seen[word]&mask) return false;
                seen[word++]|=mask;
                mask=UINT64_MAX;
            }
            mask&=UINT64_MAX>>(63-(hi&63));
            if (seen[word]&mask) return false;
            seen[word]|=mask;
            if (bin>=64 && !m[p+4] && m[idx+KFC_COARSE_COUNT]!=p+4) return false;
            p=m[p+4];
        } while(p);
    }
    return !remaining;
}

static bool extend_region(struct kfc_arena *,uint64_t,bool);

bool kfc_reserve(struct kfc_arena *a, unsigned blocks, unsigned payload) {
    if (a->young) a->next=kun298_cards.top;
    uint64_t cells=payload+(uint64_t)blocks*KFC_HEADER_CELLS;
    const kfc_cell *m=a->m;
    kfc_cell limit=kfc_budget(m,a->young);
    if (m[KFC_HIGH]<m[KFC_FRONTIER] || m[KFC_HIGH]>=KFC_HEAP_END || m[KFC_SINCE_GC]>=limit ||
        blocks>limit-m[KFC_SINCE_GC] || m[KFC_LAST_BIN]>KFC_BIN_HEAD+KFC_MAX_BIN) return false;
    /* An interior reservation is already disjoint from every old bin.
     * Its capacity is independent of the unallocated tail of the heap. */
    if (a->young) return a->next<=kun298_cards.limit &&
        (cells<=kun298_cards.limit-a->next || extend_region(a,cells,true));
    if (cells>=kfc_limit(m)-m[KFC_FRONTIER] || m[KFC_FREE]>KFC_SPAN_LIMIT) return false;
    if (!m[KFC_FREE]) return true;
    if (m[KFC_FREE]>KFC_SMALL_SPANS) {
        /* Amortize validating all bins over a sufficiently large request.
         * A declined request takes the original path before any write. */
        return blocks>=KFC_SMALL_SPANS && (uint64_t)blocks*blocks>=m[KFC_FREE]*2 && many_spans(a);
    }
    unsigned head[KFC_SMALL_SPANS], total=0;
    unsigned last=(unsigned)m[KFC_LAST_BIN], base=KFC_BIN_FIRST, pending=0;
    for (;;) {
        while (!pending) {
            if (base>last) goto checked;
            /* The last load may include tail metadata. Never use those bits. */
            pending=pending_bins(m+base);
            if (base+7>last) pending &= (1u<<(2*(last-base+1)))-1;
            base+=8;
        }
        unsigned idx=base-8+(unsigned)__builtin_ctz(pending)/2;
        pending &= pending-1;
        kfc_cell p=m[idx];
        if (idx<KFC_BIN_HEAD+64) a->small |= UINT64_C(1)<<(idx-KFC_BIN_HEAD);
        else a->large |= UINT64_C(1)<<(idx-KFC_BIN_HEAD-64);
        do {
            if (total>=m[KFC_FREE] || p<KFC_FIRST_BLOCK || p>m[KFC_FRONTIER]-KFC_HEADER_CELLS ||
                m[p]<KFC_HEADER_CELLS || m[p]>m[KFC_FRONTIER]-p || m[p+1] || bin_for((unsigned)m[p])!=idx-KFC_BIN_HEAD)
                return false;
            for (unsigned k=0;k<total;k++) {
                unsigned h=head[k];
                if (p<h+m[h] && h<p+m[p]) return false;
            }
            head[total++]=(unsigned)p;
            if (idx>=KFC_BIN_HEAD+64 && (!m[p+4] && m[idx+KFC_COARSE_COUNT]!=p+4)) return false;
            p=m[p+4];
        } while (p);
    }
checked:
    /* With a single validated free span, repeated KFC first-fit operations
     * simply advance its front. Batch its list updates until kfc_publish. */
    if (total==1 && m[KFC_FREE]==1) {
        a->cursor=head[0];
        a->remain=(unsigned)m[head[0]];
        a->prior=KFC_BIN_HEAD+bin_for(a->remain);
    }
    return total==m[KFC_FREE];
}

/* One compact record can outlive the free tail. A validated hole can
 * satisfy this transaction without a sweep. Restrict kfc_acquire to the
 * verified list head, so the allocator can never bump past the heap end. */
bool kfc_reserve_gap(struct kfc_arena *a,unsigned payload) {
    kfc_cell *m=a->m;
    if (payload>=KFC_LENGTH_LIMIT || a->used || a->split || (a->young && kun298_cards.sealed) ||
        (kun298_cards.owner==m && kun298_cards.reserved_end) ||
        !m[KFC_FREE] || m[KFC_FREE]>KFC_SPAN_LIMIT ||
        m[KFC_LAST_BIN]<KFC_BIN_FIRST || m[KFC_LAST_BIN]>KFC_BIN_HEAD+KFC_MAX_BIN ||
        m[KFC_HIGH]<m[KFC_FRONTIER] || m[KFC_HIGH]>=KFC_HEAP_END ||
        m[KFC_SINCE_GC]>=kfc_budget(m,a->young)) return false;
    struct kfc_arena trial={.m=m,.next=(unsigned)m[KFC_FRONTIER]};
    if (!many_spans(&trial)) return false;
    unsigned need=payload+KFC_HEADER_CELLS;
    for (unsigned bin=bin_for(need);bin+KFC_BIN_HEAD<=m[KFC_LAST_BIN];bin++) {
        unsigned head=(unsigned)m[KFC_BIN_HEAD+bin];
        if (!head || m[head]<need) continue;
        /* Also prove that this is a physical header, not payload. */
        unsigned h=KFC_FIRST_BLOCK;
        while (h<head) {
            if (m[h]<KFC_HEADER_CELLS || m[h]>head-h) return false;
            h+=(unsigned)m[h];
        }
        trial.small=bin<64 ? UINT64_C(1)<<bin : 0;
        trial.large=bin<64 ? 0 : UINT64_C(1)<<(bin-64);
        *a=trial;
        /* Publication changes the block count. Old and young references are
         * now intermixed: require a verified reindex or full collection
         * before any further generational tracing. */
        return true;
    }
    return false;
}

/* One value, optionally followed by its three-cell Result wrapper.
 * Only non-observing, typed calls use this entry. A fresh reservation
 * never collects. A second attempt can use ONE validated, contiguous
 * free head for the entire transaction; no part can spill to the tail. */
bool kfc_reserve_value(struct kfc_arena *a,unsigned length,bool wrapped) {
    unsigned count=1u+wrapped;
    if (length>=KFC_LENGTH_LIMIT || (wrapped && !length)) return false;
    unsigned extra=wrapped?3u:0u;
    if (kfc_reserve(a,count,length+extra)) return true;
    /* The gap preflight scans the free lists. Amortize only on outputs
     * at least four cards long; never bypass a forced collection. */
    if (length<(4u<<KFC_CARD_SHIFT) || !a->m[KFC_FREE]) return false;
    static int reuse;
    if (!reuse) {
        const char *setting=getenv("KUN_KFC_REUSE");
        reuse=(setting && !strcmp(setting,"off"))?-1:1;
    }
    if (reuse<0) return false;
    const kfc_cell *m=a->m;
    kfc_cell budget=kfc_budget(m,a->young);
    if (m[KFC_SINCE_GC]>=budget || count>budget-m[KFC_SINCE_GC]) return false;
    /* kfc_reserve_gap selects just one head. kfc_acquire's first split
     * prepends the residue in an equal or smaller class. Hence for the
     * wrapper it is the first nonempty class visible in the private mask,
     * and the residue contains at least one complete record. */
    return kfc_reserve_gap(a,length+extra+(wrapped?KFC_HEADER_CELLS:0));
}

static void insert_free(struct kfc_arena *a,unsigned base,unsigned span) {
    kfc_cell *m=a->m;
    unsigned bin=bin_for(span), idx=KFC_BIN_HEAD+bin;
    m[base]=span;
    m[base+1]=0;
    if (m[KFC_LAST_BIN]<idx) m[KFC_LAST_BIN]=idx;
    if (bin<64) a->small |= UINT64_C(1)<<bin;
    else {
        a->large |= UINT64_C(1)<<(bin-64);
        if (!m[idx]) m[idx+KFC_COARSE_COUNT]=base+4;
        if (!m[idx] || m[idx+KFC_BIN_MAX_OFFSET_IN_CELLS]<span) m[idx+KFC_BIN_MAX_OFFSET_IN_CELLS]=span;
    }
    m[base+4]=m[idx];
    m[idx]=base;
    m[KFC_FREE]++;
}

/* Bins below 64 are exact. Only the first eligible coarse bin can contain
 * undersized blocks, so every later nonempty bin accepts its head. */
unsigned kfc_acquire(struct kfc_arena *a,unsigned need,unsigned *span) {
    kfc_cell *m=a->m;
    unsigned b=bin_for(need);
    uint64_t bits=b<64 ? a->small & (UINT64_MAX<<b) : 0;
    if (bits) b=(unsigned)__builtin_ctzll(bits);
    else {
        bits=a->large;
        if (b>=64) bits&=UINT64_MAX<<(b-64);
        if (!bits) return 0;
        b=64u+(unsigned)__builtin_ctzll(bits);
    }
    unsigned idx=KFC_BIN_HEAD+b, p=(unsigned)m[idx];
    if (m[p]<need) {
        if (m[idx+KFC_BIN_MAX_OFFSET_IN_CELLS]>=need) {
            unsigned link=0, largest=0;
            while (p && m[p]<need) {
                if (m[p]>largest) largest=(unsigned)m[p];
                link=p+4;
                p=(unsigned)m[link];
            }
            if (p) {
                if (m[p+4]) {
                    m[m[idx+KFC_COARSE_COUNT]]=m[idx];
                    m[idx]=m[p+4];
                }
                m[link]=0;
                m[idx+KFC_COARSE_COUNT]=link;
                goto removed;
            }
            m[idx+KFC_BIN_MAX_OFFSET_IN_CELLS]=largest;
        }
        bits&=bits-1;
        if (!bits) return 0;
        b=64u+(unsigned)__builtin_ctzll(bits);
        idx=KFC_BIN_HEAD+b;
        p=(unsigned)m[idx];
    }
    m[idx]=m[p+4];
    if (!m[idx]) {
        if (b<64) a->small &= ~(UINT64_C(1)<<b);
        else a->large &= ~(UINT64_C(1)<<(b-64));
    }
removed:
    m[KFC_FREE]--;
    unsigned size=(unsigned)m[p];
    if (size-need>=KFC_HEADER_CELLS) insert_free(a,p+need,size-need);
    else *span=size;
    return p;
}

void kfc_publish(struct kfc_arena *a) {
    kfc_cell *m=a->m;
    if (a->prior && m[a->prior]!=a->cursor) {
        m[a->prior]=0;
        m[KFC_FREE]=0;
        if (a->remain) insert_free(a,a->cursor,a->remain);
    }
    m[KFC_BLOCKS]+=a->used;
    m[KFC_SINCE_GC]+=a->used;
    if (m[KFC_PEAK]<m[KFC_CELLS]) m[KFC_PEAK]=m[KFC_CELLS];
    if (a->young && kun298_cards.reserved_end) kfc_suffix(m,a->next);
    else m[KFC_FRONTIER]=a->next;
    if (a->young) {
        kun298_cards.frontier=(unsigned)m[KFC_FRONTIER];
        kun298_cards.top=a->next;
        kun298_cards.blocks=(unsigned)m[KFC_BLOCKS];
    }
    if (m[KFC_HIGH]<m[KFC_FRONTIER]) m[KFC_HIGH]=m[KFC_FRONTIER];
}

static int direct_alloc(struct kfc_arena *a,kfc_cell *v,bool resize) {
    kfc_cell *m=a->m;
    kfc_cell src=resize?v[0]:0;
    kfc_cell length=v[resize?1:0];
    if (length>=KFC_LENGTH_LIMIT || m[KFC_HIGH]<KFC_FIRST_BLOCK) return 0;
    kfc_cell kind,heap_mask=0,ch_mask=0;
    if (resize) {
        if (src<KFC_FIRST_BLOCK+KFC_LENGTH_OFFSET_IN_CELLS || src>=m[KFC_FRONTIER]) return 0;
        kind=m[src-4];
        if (!(kind==1 || kind==2 || kind==4 || kind==5) || !kfc_live(m,src,kind))
            return 0;
    } else {
        kind=v[1];heap_mask=v[2];ch_mask=v[3];
        if (!kind || kind>5 || heap_mask>UINT32_MAX) return 0;
    }
    if (!kfc_reserve(a,1,(unsigned)length)) return 0;
    unsigned p=kfc_alloc(a,(unsigned)length,(unsigned)kind,(unsigned)heap_mask);
    m[p-2]=ch_mask;
    unsigned filled=0;
    if (resize) {
        filled=(unsigned)(m[src]<length?m[src]:length);
        memmove(m+p+1,m+src+1,filled*sizeof *m);
    }
    if (resize && kind==KFC_REFS) {
        for (unsigned i=filled;i<length;i++) m[p+1+i]=KFC_EMPTY_STRING;
    } else if (m[KFC_HIGH]>p+1+filled) {
        unsigned clear=(unsigned)(m[KFC_HIGH]-p-1);
        if (clear>length) clear=(unsigned)length;
        if (clear>filled) memset(m+p+1+filled,0,(clear-filled)*sizeof *m);
    }
    kfc_publish(a);
    v[0]=p;
    return 1;
}

/* gc_heap_collect has already marked reachable records. Rebuild bins in
 * physical order and trim the free tail just as kh_scan does. Validate
 * the entire walk before modifying any guest cells. */
static void sweep_validated(struct kfc_arena *a) {
    kfc_cell *m=a->m;
    unsigned end=a->next;
    for (unsigned idx=KFC_BIN_FIRST;idx<=m[KFC_LAST_BIN];idx++) m[idx]=0;
    m[KFC_FREE]=m[KFC_LAST_BIN]=0;
    unsigned keep=KFC_FIRST_BLOCK;
    for (unsigned i=KFC_FIRST_BLOCK;i<end;) {
        unsigned span=(unsigned)m[i];
        if (m[i+1]) {
            if (m[i+4]) {
                m[i+4]=0;
                if (i>keep) insert_free(a,keep,i-keep);
                keep=i+span;
            } else {
                unsigned bit=i+KFC_LENGTH_OFFSET_IN_CELLS-KFC_EMPTY_STRING;
                m[KFC_BITMAP+(bit>>6)]^=UINT64_C(1)<<(bit&63);
                m[KFC_BLOCKS]--;m[KFC_CELLS]-=span;m[KFC_SWEPT]++;
            }
        }
        i+=span;
    }
    m[KFC_FRONTIER]=keep;
}

static int direct_sweep(struct kfc_arena *a) {
    kfc_cell *m=a->m;
    unsigned end=a->next;
    if (m[KFC_LAST_BIN]>KFC_BIN_HEAD+KFC_MAX_BIN || (m[KFC_LAST_BIN] && m[KFC_LAST_BIN]<KFC_BIN_FIRST)) return 0;
    for (unsigned i=KFC_FIRST_BLOCK;i<end;) {
        if (end-i<KFC_HEADER_CELLS || m[i]<KFC_HEADER_CELLS || m[i]>end-i || m[i+1]>5) return 0;
        i+=(unsigned)m[i];
    }
    sweep_validated(a);
    drop_free_tail(m,(unsigned)m[KFC_FRONTIER],end);
    return 1;
}

static int generational(struct kfc_arena *, kfc_cell *, unsigned);
static bool compact_request(struct kfc_arena *,kfc_cell *,unsigned);
static int public_heap(struct kfc_arena *,kfc_cell *,unsigned);

int kun294_kfc(kfc_cell *m,kfc_cell *v,unsigned op) {
    struct kfc_arena a;
    if (!v || !kfc_open(&a,m)) return 0;
    if (op&KFC_GEN_PUBLIC) return public_heap(&a,v,op);
    if (op&KFC_GEN_SAFE) {
        op&=~KFC_GEN_SAFE;
        if (compact_request(&a,v,op)) return 1;
    }
    switch(op) {
        case KFC_ALLOC: return direct_alloc(&a,v,false);
        case KFC_RESIZE: return direct_alloc(&a,v,true);
        case KFC_SWEEP: return direct_sweep(&a);
        default: return generational(&a,v,op);
    }
}

/* A json_parse transaction may span exactly one automatic collection.
 * Every freshly allocated object remains live until construction finishes:
 * the channel and freeze buffers, index columns, strings, Ok and document.
 * Before the first allocation preflight the physical heap and traverse
 * the caller's exact root set. Unknown handle/legacy cases refuse the path.
 * No currently constructed record has to be read by the marker. */
enum { JSON_ROOT_LIMIT=2048 };

struct roots {
    unsigned work[JSON_ROOT_LIMIT], n;
};

static bool enqueue(kfc_cell *m,struct roots *r,kfc_cell p) {
    if (!p || p==KFC_EMPTY_STRING) return true;
    if (p<KFC_FIRST_BLOCK+KFC_LENGTH_OFFSET_IN_CELLS || p>=m[KFC_FRONTIER]) return false;
    if (!kfc_live(m,p,m[p-4])) return false;
    if (m[p-1]) return true;
    if (r->n>=JSON_ROOT_LIMIT) return false;
    r->work[r->n++]=(unsigned)p;
    m[p-1]=1;
    return true;
}

static bool trace(kfc_cell *m,struct roots *r,kfc_cell src) {
    unsigned frame=m[0];
    while (frame!=KFC_FRAME_BASE) {
        if (frame<KFC_FIRST_FRAME || frame>=KFC_MARK_LIMIT || m[frame]>=frame ||
            m[frame+KFC_LOCAL_MASK]>>63 || m[frame+KFC_LOCAL_MASK-1]) return false;
        for (kfc_cell mask=m[frame+KFC_LOCAL_MASK];mask;mask&=mask-1) {
            unsigned slot=(unsigned)__builtin_ctzll(mask)+1;
            if (!enqueue(m,r,m[frame+slot])) return false;
        }
        frame=m[frame];
    }
    for (unsigned j=0;j<m[KFC_ROOTS];j++)
        if (!enqueue(m,r,m[KFC_ROOT_BASE+j])) return false;
    if (src && !m[src-1]) return false;
    for (unsigned j=0;j<r->n;j++) {
        unsigned p=r->work[j],len=(unsigned)m[p];
        if (m[p-4]==KFC_SCALAR) continue;
        if (m[p-4]==KFC_REFS) {
            for (unsigned k=1;k<=len;k++) if (!enqueue(m,r,m[p+k])) return false;
        } else if (m[p-4]==KFC_RECORD && !m[p-2]) {
            for (kfc_cell mask=m[p-3];mask;mask&=mask-1) {
                unsigned k=(unsigned)__builtin_ctzll(mask)+1;
                if (k>len || !enqueue(m,r,m[p+k])) return false;
            }
        } else return false;
    }
    return true;
}

bool kfc_json_reserve(struct kfc_arena *a, unsigned blocks,unsigned payload,kfc_cell src) {
    kfc_cell *m=a->m;
    kfc_cell limit=m[KFC_STEP]?m[KFC_STEP]:KFC_DEFAULT_STEP;
    if (m[KFC_FREE]>KFC_SMALL_SPANS || limit>KFC_HEAP_END || m[KFC_SINCE_GC]>=limit || blocks>limit || m[KFC_CH_LIVE] || m[KFC_CH_MARKS] ||
        !m[KFC_ROOTS] || m[0]<KFC_FIRST_FRAME || !kfc_string(m,src) || src==KFC_EMPTY_STRING)
        return false;
    unsigned left=(unsigned)(limit-m[KFC_SINCE_GC]);
    if (left>=blocks || !kfc_reserve(a,left,payload+(blocks-left)*KFC_HEADER_CELLS))
        return false;
    /* Reconstruct the active bitmap from physical headers before trusting
     * a single root. No link may refer to a fake header in a payload. */
    unsigned count=0,cells=0,holes=0;
    kfc_cell *bits=validation_words;
    unsigned words=(a->next-KFC_EMPTY_STRING+63)/64;
    memset(bits,0,words*sizeof *bits);
    for (unsigned p=KFC_FIRST_BLOCK;p<a->next;) {
        if (a->next-p<KFC_HEADER_CELLS || m[p]<KFC_HEADER_CELLS || m[p]>a->next-p) return false;
        if (m[p+1]) {
            if (m[p+1]>KFC_RECORD || m[p+4] || m[p+5]>m[p]-KFC_HEADER_CELLS)
                return false;
            unsigned bit=p+KFC_LENGTH_OFFSET_IN_CELLS-KFC_EMPTY_STRING;
            bits[bit/64]|=UINT64_C(1)<<(bit%64);
            ++count;
            cells+=(unsigned)m[p];
        } else {
            if (++holes>m[KFC_FREE]) return false;
            unsigned bin=KFC_BIN_HEAD+bin_for((unsigned)m[p]);
            if (bin>m[KFC_LAST_BIN]) return false;
            /* kfc_reserve has checked these finite, disjoint chains. */
            kfc_cell q=m[bin];
            while (q && q!=p) q=m[q+4];
            if (!q) return false;
        }
        p+=(unsigned)m[p];
    }
    if (memcmp(bits,m+KFC_BITMAP,words*sizeof *bits)) return false;
    if (count!=m[KFC_BLOCKS] || cells!=m[KFC_CELLS] || holes!=m[KFC_FREE]) return false;
    struct roots r;
    r.n=0;
    if (!trace(m,&r,src)) {
        while (r.n) m[r.work[--r.n]-1]=0;
        return false;
    }
    a->split=left;
    return true;
}

/* The reserved prefix is still live. Finish its bin updates and accounting,
 * then perform the same sweep at the precise allocation boundary. The
 * suffix was pre-reserved against the OLD (larger) allocation frontier. */
void kfc_json_collect(struct kfc_arena *a) {
    kfc_cell *m=a->m;
    kfc_publish(a);
    a->small=a->large=0;
    a->split=a->used=a->prior=0;
    sweep_validated(a);
    a->next=(unsigned)m[KFC_FRONTIER];
    m[KFC_SINCE_GC]=0;
    m[KFC_CYCLES]++;
    m[KFC_AUTOS]++;
    m[KFC_CH_POLL]=KFC_CH_MIN_POLL;
}

/* Optional nonmoving generational policy. */
#include "kfc3.inc"

/* Pressure-only relocation after an exact CHN3 safe point. */
#include "kfc_slide.inc"
#include "kfc_public.inc"
