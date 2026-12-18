/* CPU and OS dispatch for embedded, position-independent CHN3 loop versions.
 * The single guest is synchronous. There is no allocation or user callback
 * inside a numerical region. The undo area is never a GC root. */
#include "kfc_heap.h"
#include <cpuid.h>
#include <string.h>
#include <unistd.h>
#include <stdio.h>
#include <stdlib.h>
__attribute__((used)) static const char feature[]="KUN2913_NEST_V1";

__attribute__((used)) static const char dynamic_feature[]="KUN2916_DYNAMIC_V1";
__attribute__((used)) static const char tier_feature[]="KUN2917_TIERS_V1";
__attribute__((used)) static const char layout_feature[]="KUN2918_LAYOUT_V1";
enum { CELLS=KFC_HEAP_END-KFC_FIRST_BLOCK,
       MAX_UNDO=CELLS+(CELLS+2047)/2048+64, INITIAL=512,
       NEW_KERNEL=1u<<30, PROFILED=1u<<29, TRACE_MASK=(1u<<29)-1 };
/* Only the current guest executes a transaction. A request for growth
 * must return before any payload, frame, or undo word has been touched. */
static _Alignas(64) kfc_cell initial[INITIAL];
static kfc_cell *workspace;
static kfc_cell capacity=INITIAL;
typedef int (*kernel)(kfc_cell *,kfc_cell *);
typedef int (*dynamic_kernel)(kfc_cell *,kfc_cell *,kfc_cell,kfc_cell *);

static int reserve_checkpoint(kfc_cell words,kfc_cell limit) {
    if (words>limit) return 0;
    if (words<=capacity) return 1;
    if (words>MAX_UNDO || getenv("KUN_B29_FIXED_UNDO")) return 0;
    kfc_cell next=capacity+capacity/2;
    if (next<words) next=words;
    if (next>limit) next=limit;
    kfc_cell *tmp=realloc(workspace,(size_t)next*sizeof(*tmp));
    if (!tmp) return 0;
    workspace=tmp;
    capacity=next;
    return 1;
}

/* The compiler gives each eligible region an ordinal, local to its
 * immutable native image. No pointers into the guest heap are cached. */
enum { SITES=32, PROMOTE=1024, SAMPLE=32, HOT=3, LARGE=4096 };
enum { WAYS=4, INTEGER_REGION=4, ADAPT_LOG=8 };
enum { TO_DENSE=1025 };
struct feedback {
    uint64_t shape;
    unsigned visits, heat, failures, wait, skips, retries, transfers, dense;
};
struct profiles {
    const int32_t *table;
    unsigned last,used,evict,visits;
    struct feedback entries[WAYS];
};
static struct profiles sites[SITES];

/* A hit on the most recent shape is a single equality test. Slots hold
 * lengths and alias flags only, never a guest/host object address. */
static struct feedback *lookup(struct profiles *s,uint64_t key,int *changed) {
    ++s->visits;
    if (s->used && s->entries[s->last].shape==key) return &s->entries[s->last];
    *changed=s->used!=0;
    for (unsigned i=0; i<s->used; ++i) {
        if (s->entries[i].shape==key) {
            s->last=i;
            return &s->entries[i];
        }
    }
    unsigned k=s->used<WAYS ? s->used++ : s->evict++%WAYS;
    s->last=k;
    s->entries[k]=(struct feedback){.shape=key};
    return &s->entries[k];
}
typedef int (*tier_kernel)(kfc_cell *,kfc_cell *,kfc_cell,kfc_cell *,kfc_cell);

static unsigned extent(const kfc_cell *m,unsigned fp,int slot) {
    if (slot<1 || slot>63) return 0;
    kfc_cell p=m[fp+slot];
    /* This hint confers no authority: kernels validate the whole layout.
     * Read only the length word of a live payload with a verified bit. */
    if (p<KFC_FIRST_BLOCK+KFC_LENGTH_OFFSET_IN_CELLS || p>=m[KFC_FRONTIER]) return 0;
    unsigned bit=(unsigned)(p-KFC_EMPTY_STRING);
    if (!((m[KFC_BITMAP+(bit>>6)]>>(bit&63))&1)) return 0;
    return (unsigned)m[p];
}
static uint64_t layout(const kfc_cell *m,unsigned fp,const int32_t *t,int *large) {
    unsigned first=extent(m,fp,t[7]), second=extent(m,fp,t[8]);
    int alias=t[7]>0 && t[7]<=63 && t[8]>0 && t[8]<=63 &&
              m[fp+t[7]]==m[fp+t[8]];
    *large=first>=LARGE || second>=LARGE || (t[6]&1);
    if (t[9]>0 && t[9]<=63 && t[10]>=0 && t[10]<=63) {
        int64_t start=(int64_t)m[fp+t[9]];
        int64_t limit=t[10] ? (int64_t)m[fp+t[10]] : t[11];
        uint64_t distance=start<=limit ? (uint64_t)limit-(uint64_t)start :
                                        (uint64_t)start-(uint64_t)limit;
        *large |= distance>=LARGE;
    }
    return (uint64_t)first | ((uint64_t)second<<32) | ((uint64_t)alias<<63);
}
static int launch(const char *entry,kfc_cell *m,kfc_cell usable,
                  unsigned flags,kfc_cell budget) {
    kfc_cell need=0;
    for (int pass=0;pass<2;pass++) {
        kfc_cell *undo=workspace?workspace:initial;
        int result=(flags&PROFILED)
            ? ((tier_kernel)entry)(m,undo,capacity,&need,budget)
            : ((dynamic_kernel)entry)(m,undo,capacity,&need);
        if (result>=0 || result==-2) return result;
        if (pass || need<=capacity || !reserve_checkpoint(need,usable+(usable+2047)/2048+64))
            break;
    }
    return 0;
}

static unsigned select_isa(void) {
    unsigned a,b,c,d;
    if (!__get_cpuid(1,&a,&b,&c,&d) || !(c&bit_OSXSAVE) || !(c&bit_AVX) ||
        !(c&bit_SSE4_2) || !(c&bit_POPCNT)) return 0;
    __asm__ volatile("xgetbv":"=a"(a),"=d"(d):"c"(0));
    unsigned state=a;
    if ((state&6)!=6 || !__get_cpuid_count(7,0,&a,&b,&c,&d) || !(b&bit_AVX2)) return 0;
    unsigned need=bit_AVX512F|bit_AVX512DQ|bit_AVX512VL|bit_AVX512BW;
    return ((state&0xe6)==0xe6 && (b&need)==need) ? 2 : 1;
}
int kun2913_run(kfc_cell *m,const int32_t *table) {
    static int chosen=-1;
    if (chosen<0) chosen=(int)select_isa();
    unsigned fp=(unsigned)m[0];
    const unsigned ceiling=kfc_limit(m);
    if (m[0]!=fp || fp<KFC_FIRST_FRAME || fp>=KFC_CALL_LIMIT ||
        m[KFC_ROOTS]>KFC_ROOT_LIMIT-64 || m[KFC_ROOTS]!=m[fp+KFC_SHADOW] ||
        m[KFC_FRONTIER]<KFC_FIRST_BLOCK || m[KFC_FRONTIER]>=ceiling || ceiling>KFC_HEAP_END) return 0;
    kfc_cell usable=ceiling-KFC_FIRST_BLOCK;
    unsigned isa=(unsigned)chosen;
    while (isa && !table[isa]) --isa;
    unsigned flags=(unsigned)table[3];
    unsigned saved=0;
    int fp_state=!(flags&PROFILED) || !(table[6]&INTEGER_REGION);
    if (fp_state) {
        __asm__ volatile("stmxcsr %0":"=m"(saved));
        if ((saved&0xffc0u)!=0x1f80u) return 0;
    }
    static int enabled=-1,trace;
    if (enabled<0) {
        const char *value=getenv("KUN_B29_TIERS");
        enabled=!value || strcmp(value,"off");
        value=getenv("KUN_B29_TIER_TRACE");
        trace=value && !strcmp(value,"1");
    }
    struct feedback *site=NULL;
    const char *reason="fixed";
    unsigned top=isa;
    kfc_cell budget=0;
    int skip=0,dense=0,changed=0,reuse=0;
    struct profiles *cache=NULL;
    if ((flags&PROFILED) && enabled) {
        if ((unsigned)table[4]>=SITES) return 0;
        cache=&sites[table[4]];
        if (cache->table!=table) *cache=(struct profiles){.table=table};
        int large=0;
        uint64_t shape=layout(m,fp,table,&large);
        site=lookup(cache,shape,&changed);
        ++site->visits;
        if (site->wait) {
            --site->wait;
            ++site->skips;
            skip=1;
            reason="backoff";
        } else {
            int retry=site->failures!=0;
            if (retry) ++site->retries;
            if (large || site->heat>=HOT) {
                reason=large?"large":"warm";
            } else {
                isa=0;
                if (top && (table[6]&2)) budget=SAMPLE+1;
                reason="cold";
            }
            if (site->dense && (table[6]&ADAPT_LOG)) reuse=1;
            if (changed) reason="layout";
            else if (retry) reason="retry";
        }
    }
    int ok=0;
    if (!skip) {
        const char *entry=(const char *)table+table[isa];
        if (flags&NEW_KERNEL) {
            if (reuse) {
                ok=launch((const char *)table+table[12],m,usable,flags,0);
                if (ok==-2) reuse=0;
                else dense=1;
            }
            if (!reuse) ok=launch(entry,m,usable,flags,budget);
            /* A pilot may stop only at a fully committed loop header.
             * If the next tier rejects the remaining suffix, the VM
             * resumes there, preserving exactly the committed prefix. */
            if (ok==PROMOTE && budget && site) {
                isa=top;
                site->heat=HOT;
                ++site->transfers;
                reason="transfer";
                ok=launch((const char *)table+table[isa],m,usable,flags,0);
            }
            if (ok==TO_DENSE && (flags&PROFILED) && (table[6]&ADAPT_LOG)) {
                ok=launch((const char *)table+table[12],m,usable,flags,0);
                dense=1;
            }
            if (ok<0) ok=0;
        } else if (reserve_checkpoint(usable,usable)) {
            ok=((kernel)entry)(m,workspace?workspace:initial);
        }
        if (site) {
            if (ok) {
                if (site->heat<HOT) ++site->heat;
                /* Limit speculative reuse. Measure again after three
                 * calls even if the shape has not changed. */
                if (reuse) --site->dense;
                else site->dense=dense?3:0;
                site->failures=site->wait=0;
            } else {
                site->heat=site->dense=0;
                if (site->failures<6) ++site->failures;
                if (site->failures>=2) site->wait=1u<<(site->failures-1);
            }
        }
    }
    if (site && trace) {
        char line[360];
        int n=snprintf(line,sizeof line,
            "B29 tier pc=%u entry=%u tier=%s reason=%s result=%s heat=%u misses=%u skips=%u retries=%u transfers=%u way=%u shapes=%u local=%u log=%s\n",
            (unsigned)table[5],cache->visits,skip?"skip":isa?"high":"base",reason,
            ok?"commit":"replay",site->heat,site->failures,site->skips,site->retries,site->transfers,
            cache->last,cache->used,site->visits,
            !ok?"none":dense?(reuse?"reuse":"dense"):
            (table[6]&ADAPT_LOG)?"sample":"fixed");
        if (n>0 && (unsigned)n<sizeof line) {
            ssize_t sent=write(STDERR_FILENO,line,(size_t)n);
            (void)sent;
        }
    }
    if(fp_state) __asm__ volatile("ldmxcsr %0"::"m"(saved));
    if (flags&TRACE_MASK) {
        char line[120];
        int len=snprintf(line,sizeof line,"B29 numeric pc=%u isa=%s status=%s\n",
            (flags&TRACE_MASK)-1,isa==2?"avx512":isa?"avx2":"scalar",ok?"commit":"replay");
        if (len>0 && (unsigned)len<sizeof line) {
            ssize_t ignored=write(STDERR_FILENO,line,(size_t)len);
            (void)ignored;
        }
    }
    return ok;
}
