/* Scoped KFC fast calls for CHN3 and native providers.
 * Reserve all blocks before the first allocation. A failed reservation
 * leaves guest cells untouched. Publish the batch before returning a root.
 * Only the explicit JSON batch protocol can cross one collection.
 * A host pointer to this arena must never survive a guest call. */
#ifndef KFC_HEAP_H
#define KFC_HEAP_H
#include <stdint.h>
#include <stdbool.h>
#include "kfc_abi.h"

typedef uint64_t kfc_cell;
/* Every allocation path consults the same active ceiling. A fast path
 * crossing it must replay ordinary allocation, including its one GC and
 * final search of coalesced spans. Only the Feed helper grows this limit. */
static inline unsigned kfc_limit(const kfc_cell *m) {
#if KFC_ABI_VERSION == 4
    kfc_cell limit=m[KFC_CAPACITY];
    if (!limit || m[KFC_FIXED]) return 1048576;
    if (limit==1572864 || limit==2621440 || limit==3670016)
        return (unsigned)limit;
    if (!m[KFC_COMPAT] && m[KFC_WIDE_OFFSET]==KFC_BITMAP-3670016u &&
        (limit==4718592 || limit==8912896 || limit==17301504 || limit==KFC_HEAP_END))
        return (unsigned)limit;
    return 0; /* corrupted private metadata cannot widen access */
#else
    (void)m;
    return KFC_HEAP_END;
#endif
}

enum { KFC_SMALL_SPANS=16, KFC_SPAN_LIMIT=1024 };
enum { KFC_SCALAR=1, KFC_REFS=2, KFC_RECORD=3 };
/* Per-process VM state, outside the guest address space. The two initial words
 * and dirty bitset are also consumed by the guarded CHN3 store barrier. */
enum { KFC_CARDS=(KFC_HEAP_END-KFC_EMPTY_STRING)>>KFC_CARD_SHIFT };
struct kfc_region {
    kfc_cell base, limit, dirty[KFC_CARDS/64];
    const kfc_cell *owner;
    kfc_cell epoch;
    unsigned top, frontier, blocks, reserved_end;
    /* Zero preserves the original budget. Never override an explicit step. */
    unsigned object_budget;
    bool sealed; /* A large backing store ends this allocation run. */
};
extern struct kfc_region kun298_cards;

static inline kfc_cell kfc_budget(const kfc_cell *m,bool young) {
    if (m[KFC_STEP]) return m[KFC_STEP];
    return young && kun298_cards.object_budget ? kun298_cards.object_budget : KFC_DEFAULT_STEP;
}

static inline bool kfc_young(const kfc_cell *m) {
    const struct kfc_region *r=&kun298_cards;
    return r->owner==m && r->base && r->epoch==m[KFC_CYCLES] &&
        r->frontier==m[KFC_FRONTIER] && r->blocks==m[KFC_BLOCKS];
}

/* False positives are filtered through an exact per-card pointer mask.
 * A zero/old overwrite need not clear a card: other fields can share it. */
static inline void kfc_barrier(const kfc_cell *m,kfc_cell dst,kfc_cell value) {
    struct kfc_region *r=&kun298_cards;
    if (r->owner==m && dst>=KFC_FIRST_BLOCK && dst<KFC_HEAP_END &&
            (dst<r->base || dst>=r->limit) && value>=r->base && value<r->limit) {
        unsigned card=(unsigned)(dst-KFC_EMPTY_STRING)>>KFC_CARD_SHIFT;
        r->dirty[card>>6]|=UINT64_C(1)<<(card&63);
    }
}

/* An interior nursery is removed from the old bins until a major sweep.
 * Its unused suffix always carries a walkable, unallocated header. */
static inline void kfc_suffix(kfc_cell *m,unsigned top) {
    m[top]=kun298_cards.reserved_end-top;
    m[top+1]=m[top+4]=0;
}

struct kfc_arena {
    kfc_cell *m;
    unsigned next, used, split;
    bool young;
    uint64_t small, large;
    unsigned cursor, remain, prior;
};

static inline bool kfc_open(struct kfc_arena *a, kfc_cell *m) {
    if (!m || m[0]<KFC_FRAME_BASE || m[0]>=KFC_CALL_LIMIT ||
        m[KFC_ROOTS]>=KFC_ROOT_LIMIT-32 || m[KFC_FRONTIER]<KFC_FIRST_BLOCK ||
        m[KFC_FRONTIER]>=kfc_limit(m)) return false;
    *a=(struct kfc_arena){.m=m,.next=(unsigned)m[KFC_FRONTIER],.young=kfc_young(m)};
    return true;
}

static inline bool kfc_live(const kfc_cell *m, kfc_cell p, unsigned kind) {
    if (p < KFC_FIRST_BLOCK+KFC_LENGTH_OFFSET_IN_CELLS || p >= m[KFC_FRONTIER]) return false;
    unsigned bit=(unsigned)(p-KFC_EMPTY_STRING);
    return ((m[KFC_BITMAP+(bit>>6)]>>(bit&63))&1) &&
        m[p-4]==kind && m[p-5]<=m[KFC_FRONTIER]-(p-5) && m[p-5]>=KFC_HEADER_CELLS && m[p]<=m[p-5]-KFC_HEADER_CELLS;
}

static inline bool kfc_string(const kfc_cell *m, kfc_cell p) {
    return p==KFC_EMPTY_STRING ? m[p]==0 : kfc_live(m,p,KFC_SCALAR);
}

bool kfc_reserve_gap(struct kfc_arena *a,unsigned payload);
bool kfc_reserve_value(struct kfc_arena *a,unsigned length,bool wrapped);
bool kfc_reserve(struct kfc_arena *a, unsigned blocks, unsigned payload);
/* Called only after kfc_reserve has validated a multi-span free list. */
unsigned kfc_acquire(struct kfc_arena *a,unsigned need,unsigned *span);

bool kfc_json_reserve(struct kfc_arena *,unsigned,unsigned,kfc_cell);
void kfc_json_collect(struct kfc_arena *);

static inline unsigned kfc_alloc(struct kfc_arena *a, unsigned len, unsigned kind, unsigned mask) {
    kfc_cell *m=a->m;
    if (a->split && a->used==a->split) kfc_json_collect(a);
    unsigned span=len+KFC_HEADER_CELLS;
    unsigned header=0;
    if (a->prior) {
        if (span<=a->remain) {
            header=a->cursor;
            if (a->remain-span<KFC_HEADER_CELLS) span=a->remain;
            a->remain-=span;
            a->cursor+=span;
        }
    } else if (!a->young && m[KFC_FREE]) header=kfc_acquire(a,span,&span);
    if (!header) {
        header=a->next;
        a->next+=span;
    }
    unsigned p=header+KFC_LENGTH_OFFSET_IN_CELLS;
    m[p-5]=span;
    m[p-4]=kind;
    m[p-3]=mask;
    m[p-2]=0;
    m[p-1]=a->split!=0;
    m[p]=len;
    unsigned bit=p-KFC_EMPTY_STRING;
    m[KFC_BITMAP+(bit>>6)] |= UINT64_C(1) << (bit&63);
    a->used++;
    m[KFC_CELLS]+=span;
    return p;
}

void kfc_publish(struct kfc_arena *a);
int kun294_kfc(kfc_cell *m, kfc_cell *v, unsigned op);
#endif
