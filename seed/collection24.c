/* Guarded container operations. Every allocation uses a non-collecting reservation.
 * Return zero without changing the guest heap to enter ordinary checked Kun.
 * No object address escapes this call; no guest pointer is a host pointer. */
#include <stdint.h>
#include "kfc_heap.h"
#include <stddef.h>
#include <string.h>
#include <stdatomic.h>

typedef uint64_t cell;
enum { HEAP = KFC_VM_CELLS, FIRST = KFC_FIRST_BLOCK };
enum { LIST_LENGTH=1, LIST_PUSH, LIST_GET, LIST_SET, LIST_POP, MAP_PROBE, STRING_EQUAL,
       MAP_GET, MAP_PUT, MAP_HAS, MAP_LEN,
       MAP_IADD, MAP_ISUB, MAP_IMUL, MAP_ADD, MAP_SUB, MAP_MUL, MAP_XOR };

static int valid(const cell *m, cell p) {
    return p < HEAP && m[p] < HEAP-p;
}
static int equal(const cell *m, cell a, cell b) {
    return m[a] == m[b] && (a == b ||
           !memcmp(m+a+1, m+b+1, (size_t)m[a]*sizeof(cell)));
}

/* A hint is just a candidate bucket number. No map/key address or value is
 * kept, and hits are proven against live objects. Deletion, rehash, an
 * unrelated map or reuse of a guest heap address may invalidate the hint.
 * All those cases are ordinary misses. The table does not own GC roots. */
static _Atomic uint32_t buckets[4096];

typedef struct {
    cell keys, tags, size, slot;
    _Atomic uint32_t *hint;
} lookup;

static inline unsigned hint_id(cell map, cell key) {
    return (map & 4095) ^ (((uint32_t)key * 2654435761u) >> 20);
}

/* Extend the existing numeric hint with a second candidate on adaptive
 * inserts. Never persist the guest key itself. Each candidate is validated
 * against the current public table, including after GC or a deletion. */
static inline void remember_slot(_Atomic uint32_t *where,unsigned slot,bool pair) {
    if (pair && slot<=32767) {
        unsigned older=atomic_load_explicit(where,memory_order_relaxed);
        if (older&UINT32_C(0x80000000)) older&=32767u;
        if (older<=32767 && older!=slot)
            slot|=UINT32_C(0x80000000)|(older<<15);
    }
    atomic_store_explicit(where,slot,memory_order_relaxed);
}
static inline bool hint_matches(const cell *m,cell keys,cell tags,cell n,cell key,unsigned slot) {
    if (!slot || slot>n || m[tags+slot]!=1) return false;
    cell existing=m[keys+slot];
    return key==existing || (valid(m,existing) && equal(m,existing,key));
}

/* 2^31 == 1 mod (2^31-1). For a byte input the high word of
 * 257*h+byte+1 is <=257. A single subtraction after folding suffices. */
static inline uint32_t hash_key(const cell *m, cell key) {
    cell h=17;
    for (cell i=0;i<m[key];i++) {
        cell ch=m[key+1+i], v=h*257+ch+1;
        if (ch>255) { h=v%2147483647; continue; }
        h=(v & 2147483647)+(v>>31);
        if (h>=2147483647) h-=2147483647;
    }
    return (uint32_t)h;
}

static int probe(const cell *m, cell map, cell key, lookup *p) {
    if (map<FIRST || map>HEAP-6 || m[map]!=5 || !valid(m,key)) return 0;
    const cell keys=m[map+3], tags=m[map+4];
    if (keys<FIRST || tags<FIRST || !valid(m,keys) || !valid(m,tags) ||
        m[keys]!=m[tags] || !m[keys]) return 0;
    const cell n=m[keys];
    p->keys=keys;
    p->tags=tags;
    p->size=n;
    p->hint=&buckets[hint_id(map,key)];
    unsigned packed=atomic_load_explicit(p->hint,memory_order_relaxed);
    unsigned hint=(packed>>31) ? packed&32767u : packed;
    if (hint_matches(m,keys,tags,n,key,hint)) {
        p->slot=hint;
        return 1;
    }
    if ((packed>>31) && hint_matches(m,keys,tags,n,key,(packed>>15)&32767u)) {
        p->slot=(packed>>15)&32767u;
        return 1;
    }
    cell hash=hash_key(m,key), unused=n;
    cell pos=(n&(n-1)) ? hash%n : hash&(n-1);
    for (cell i=0;i<n;i++) {
        const cell tag=m[tags+1+pos];
        if (tag==0) {
            p->slot=(unused==n ? pos : unused)+1;
            return 1;
        }
        if (tag==1) {
            const cell existing=m[keys+1+pos];
            if (!valid(m,existing)) return 0;
            if (equal(m,existing,key)) {
                p->slot=pos+1;
                atomic_store_explicit(p->hint,(uint32_t)p->slot,memory_order_relaxed);
                return 1;
            }
        } else if (tag==2 && unused==n) unused=pos;
        if (++pos==n) pos=0;
    }
    if (unused==n) return 0;
    p->slot=unused+1;
    return 1;
}

/* Unsigned arithmetic wraps as in CHV1. A signed overflow takes the slow
 * path with the original map untouched, preserving the exact diagnostic. */
static int update(unsigned op, cell lhs, cell rhs, cell *out) {
    int64_t v;
    switch(op) {
    case MAP_IADD: if (__builtin_add_overflow((int64_t)lhs,(int64_t)rhs,&v)) return 0; break;
    case MAP_ISUB: if (__builtin_sub_overflow((int64_t)lhs,(int64_t)rhs,&v)) return 0; break;
    case MAP_IMUL: if (__builtin_mul_overflow((int64_t)lhs,(int64_t)rhs,&v)) return 0; break;
    case MAP_ADD: *out=lhs+rhs; return 1;
    case MAP_SUB: *out=lhs-rhs; return 1;
    case MAP_MUL: *out=lhs*rhs; return 1;
    case MAP_XOR: *out=lhs^rhs; return 1;
    default: return 0;
    }
    *out=(cell)v;
    return 1;
}

/* The loop contains no allocation, aliasing write, call or bailout between
 * updates. Commit only if key and bucket are already present. For signed
 * add/sub, all partial sums are monotone. Their endpoints prove every
 * intermediate result fits. An overflow re-enters the original loop. */
static int repeat_value(cell *m, cell *v, unsigned op) {
    cell here=v[4],end=v[5],map=v[0],key=v[1];
    if (here>=end || end>INT64_MAX) return 0;
    lookup p;
    if (!probe(m,map,key,&p) || m[p.tags+p.slot]!=1) return 0;
    cell data=m[map+1];
    if (data<FIRST || !valid(m,data) || m[data]!=p.size) return 0;
    cell addr=data+p.slot;
    /* A value cell must not change any future probe or key. */
    if ((addr>=map && addr<=map+5) || (addr>=p.keys && addr<=p.keys+p.size) ||
        (addr>=p.tags && addr<=p.tags+p.size) || (addr>=key && addr<=key+m[key])) return 0;
    cell stored=m[p.keys+p.slot];
    if (addr>=stored && addr<=stored+m[stored]) return 0;
    cell count=end-here, x=m[addr], y=v[3];
    switch (op) {
    case MAP_IADD: case MAP_ISUB: {
        __int128 step=(int64_t)y;
        if (op==MAP_ISUB) step=-step;
        __int128 result=(int64_t)x+step*count;
        if (result<INT64_MIN || result>INT64_MAX) return 0;
        x=(cell)result;
        break;
    }
    case MAP_ADD: x+=count*y;break;
    case MAP_SUB: x-=count*y;break;
    case MAP_XOR: if (count&1) x^=y;break;
    default:return 0;
    }
    m[addr]=x;
    return 1;
}

/* Batch ABI v1. A marker in the runtime gates all new calls, so a compiler
 * given an old CHN3 template falls back to the existing scalar update. */
__attribute__((used)) static const char map_abi[] = "KUN296_MAP_BATCH_V1";
enum { MAP_BATCH=26, MAP_PUT_GROW=27, MAP_GROW_BASE=48, MAP_CACHE=2048 };

static int table_valid(const cell *m, cell map) {
    if (m[KFC_FRONTIER]>=KFC_HEAP_END ||
        !kfc_live(m,map,KFC_RECORD) || m[map]!=5 || m[map-3]!=13) return 0;
    const cell d=m[map+1],k=m[map+3],t=m[map+4];
    if (d==t || !kfc_live(m,d,KFC_SCALAR) || !kfc_live(m,k,KFC_REFS) ||
        !kfc_live(m,t,KFC_SCALAR)) return 0;
    return m[k] && m[k]==m[d] && m[k]==m[t] && m[map+2]<=m[map+5] && m[map+5]<=m[k];
}

#include "map_index.inc"
#include "map_adapt.inc"

/* A rehash has stable order and exactly four allocations in Kun. Reserve
 * that same shape up front. If the reservation could trigger collection or
 * touch an unknown object, keep every guest cell unchanged. From the first
 * allocation onwards, all source accesses and probe termination are proven. */
static int rebuild(cell *m, cell map, cell key, cell value, struct map_index *ix) {
    struct kfc_arena arena;
    if (!kfc_open(&arena,m) || !table_valid(m,map) || !kfc_string(m,key)) return 0;
    cell d=m[map+1], k=m[map+3], t=m[map+4];
    unsigned n=(unsigned)m[k], count=(unsigned)m[map+2];
    if (n<2 || (n&(n-1))) return 0;
    unsigned cap=(count*2>=n ? 2*n : n), live=0;
    if (count+1>=cap || !kfc_reserve(&arena,4,5+3*cap)) return 0;
    for (unsigned i=1;i<=n;i++) {
        if (m[t+i]>2) return 0;
        if (m[t+i]==1) {
            if (!kfc_string(m,m[k+i])) return 0;
            ++live;
        }
    }
    if (live!=count) return 0;

    unsigned fresh=kfc_alloc(&arena,5,KFC_RECORD,13);
    unsigned data=kfc_alloc(&arena,cap,KFC_SCALAR,0);
    unsigned keys=kfc_alloc(&arena,cap,KFC_REFS,0);
    unsigned tags=kfc_alloc(&arena,cap,KFC_SCALAR,0);
    memset(m+data+1,0,cap*sizeof(*m));
    for (unsigned i=1;i<=cap;i++) m[keys+i]=KFC_EMPTY_STRING;
    memset(m+tags+1,0,cap*sizeof(*m));
    /* With a tombstone-free index every live slot has a known hash.
     * Rehash in public slot order, including after an equal-key update. */
    bool cached=ix && ix->cap==n && cap==n*2 && cap<=INDEX_CAP;
    if (cached) memcpy(ix->prior,ix->hash,n*sizeof ix->hash[0]);
    if (ix) {
        index_clear(ix,cap);
        if (ix->identity) memset(ix->identity,0,ID_WORDS*sizeof(*ix->identity));
    }
    for (unsigned i=1;i<=n+1;i++) {
        if (i<=n && m[t+i]!=1) continue;
        cell x=i>n ? key : m[k+i];
        uint32_t h=cached && i<=n ? ix->prior[i-1] : hash_key(m,x);
        unsigned j=h&(cap-1);
        if (ix && ix->cap) {
            j=index_hole(ix,h)-1;
            index_add(ix,j+1,h);
            if (ix->identity) identity_set(ix->identity,x,j+1);
        } else while (m[tags+1+j]) j=(j+1)&(cap-1);
        m[tags+1+j]=1;
        m[keys+1+j]=x;
        m[data+1+j]=i>n ? value : m[d+i];
        /* The next probe still checks the slot against the current key. */
        remember_slot(&buckets[hint_id(map,x)],j+1,ix && ix->identity);
    }
    m[fresh+1]=data; m[fresh+2]=count; m[fresh+3]=keys;
    m[fresh+4]=tags; m[fresh+5]=count;
    kfc_publish(&arena);
    m[map+1]=data; m[map+2]=count+1; m[map+3]=keys;
    m[map+4]=tags; m[map+5]=count+1;
    kfc_barrier(m,map+1,data);
    kfc_barrier(m,map+3,keys);
    kfc_barrier(m,map+4,tags);
    return 1;
}

/* Apply one ordered update. Only a successful non-growing write yields a
 * reusable slot. Rehash changes the location of every key. */
static int increment(cell *m, cell map, cell key, unsigned op, cell fallback,
                     cell rhs, int resize, uint32_t *known, struct map_index *ix) {
    lookup p;
    unsigned candidate=0;
    uint32_t hash=0;
    if (ix && ix->cap) index_probe(ix,m,map,key,&p,&candidate,&hash);
    else if (!probe(m,map,key,&p)) return 0;
    cell data=m[map+1], slot=p.slot, tag=m[p.tags+slot], value=rhs;
    if (data<FIRST || !valid(m,data) || m[data]!=p.size) return 0;
    if (op!=MAP_PUT && !update(op,tag==1 ? m[data+slot] : fallback,rhs,&value))
        return 0;
    if (tag!=1) {
        if (tag>2 || m[map+5]>p.size || m[map+2]>=p.size) return 0;
        if (m[map+5]*4>=p.size*3) {
            if (!resize || !rebuild(m,map,key,value,ix)) return 0;
            *known=0;
            return 1;
        }
        if (!tag) ++m[map+5];
        m[p.tags+slot]=1;
        m[p.keys+slot]=key;
        kfc_barrier(m,p.keys+slot,key);
        ++m[map+2];
        if (ix && ix->cap) index_store(ix,candidate,(unsigned)slot,hash);
        remember_slot(p.hint,(uint32_t)slot,ix && ix->identity);
    }
    m[data+slot]=value;
    *known=(uint32_t)slot;
    return 1;
}

/* v = map, string vector, fallback, delta, counter, end, stride, period,
 * mode (0 linear, 1 period, 2 length), operation, resize, last key.
 * Return 0 on no progress. After any successful prefix, publish the next
 * counter and last key. The caller runs the first rejected iteration via
 * the original code, with the correct roots, position and order of errors. */
static int batch(cell *m, cell *v,struct map_index *ix,bool adapt) {
    cell map=v[0],src=v[1],start=v[4],end=v[5],step=v[6],mode=v[8];
    if (!table_valid(m,map) || !kfc_live(m,src,KFC_REFS)) return 0;
    if (mode>=4) { end=v[5]=m[src]; mode-=4; }
    if (src==m[map+3] || start>=end || end>INT64_MAX || step>INT64_MAX ||
        mode>2 || v[9]<MAP_IADD || v[9]>MAP_XOR) return 0;
    cell n=m[src],period=mode==2 ? n : v[7];
    if (!n || (mode && (!period || period>n)) ||
        (end>1 && step>INT64_MAX/(end-1))) return 0;
    cell pos=start*step;
    if (mode) { pos%=period; step%=period; }
    else if ((end-1)*step>=n) return 0;
    /* Distinct immutable source indices may have the same key. Once an
     * index resolves, its slot cannot change until a rebuild: the recognized
     * body contains neither a deletion nor a store through any other alias.
     * Never retain this cache across a guest call, GC, or a loop invocation. */
    /* Linear input can revisit the same immutable string at many indices.
     * Cache by full guest identity inside this non-collecting operation.
     * Bound collisions to four checks, and invalidate on any rebuild.
     * Equal bytes at different addresses still use the normal content probe. */
    enum { KEY_BITS=12, KEY_BUCKETS=1u<<KEY_BITS };
    union { uint32_t slots[MAP_CACHE]; cell bykey[KEY_BUCKETS]; uint32_t identity[ID_WORDS]; } cache;
    unsigned cached=(mode && period<=MAP_CACHE ? (unsigned)period : 0);
    int bykey=!cached && end-start>=128;
    if (ix && end-start<128) ix=NULL;
    if (ix) {
        index_open(ix,m,map);
        ix->identity=adapt && bykey && !mode && step==1 && ix->cap ? cache.identity : NULL;
    }
    cell data=m[map+1], here=start, last=pos;
    unsigned op=(unsigned)v[9];
    if (ix && ix->identity) {
        memset(cache.identity,0,sizeof cache.identity);
        const cell operand=v[3];
        while (here<end) {
            cell key=m[src+1+here];
            uint32_t slot=identity_slot(cache.identity,key);
            if (slot) {
                cell value;
                cell lhs=m[data+slot];
                if (op==MAP_IADD || op==MAP_ISUB) {
                    int64_t signed_result;
                    if (op==MAP_IADD ? __builtin_add_overflow((int64_t)lhs,(int64_t)operand,&signed_result)
                                     : __builtin_sub_overflow((int64_t)lhs,(int64_t)operand,&signed_result))
                        goto publish;
                    value=(cell)signed_result;
                } else if (!update(op,lhs,operand,&value)) goto publish;
                m[data+slot]=value;
            } else {
                if (!kfc_string(m,key) || !increment(m,map,key,op,v[2],v[3],v[10]!=0,&slot,ix))
                    goto publish;
                if (slot) identity_set(cache.identity,key,slot);
                else {
                    data=m[map+1];
                    if (!ix->cap) { last=here++; break; }
                }
            }
            last=here++;
        }
        if (here==end) goto publish;
        ix->identity=NULL;
        pos=here;
    }
    if (cached) memset(cache.slots,0,cached*sizeof(*cache.slots));
    else if (bykey) memset(cache.bykey,0,sizeof cache.bykey);
    for (; here<end; ++here) {
        uint32_t slot=cached ? cache.slots[pos] : 0;
        unsigned index=0;
        if (bykey) {
            cell key=m[src+1+pos];
            index=((uint32_t)key*2654435761u)>>(32-KEY_BITS);
            for (unsigned probe_id=0;probe_id<4;probe_id++) {
                cell pair=cache.bykey[index];
                if ((pair>>32)==key) { slot=(uint32_t)pair; break; }
                if (!pair || probe_id==3) break;
                index=(index+1)&(KEY_BUCKETS-1);
            }
        }
        if (slot) {
            cell value;
            if (!update(op,m[data+slot],v[3],&value)) break;
            m[data+slot]=value;
        } else {
            cell key=m[src+1+pos];
            if (!kfc_string(m,key) || !increment(m,map,key,op,v[2],v[3],v[10]!=0,&slot,ix))
                break;
            if (!slot) {
                data=m[map+1];
                if (cached) memset(cache.slots,0,cached*sizeof(*cache.slots));
                else if (bykey) memset(cache.bykey,0,sizeof cache.bykey);
            } else if (cached) cache.slots[pos]=slot;
            else if (bykey) cache.bykey[index]=(key<<32)|slot;
        }
        last=pos;
        pos+=step;
        if (mode && pos>=period) pos-=period;
    }
publish:
    if (start==here) return 0;
    v[4]=here; v[11]=m[src+1+last];
    /* hcl_index side registers. The frame mask and root scratch are
     * completed by the caller, after the last non-collecting allocation. */
    cell diff=src-KFC_EMPTY_STRING;
    m[3]=last; m[4]=n; m[14]=0; m[15]=src;
    m[KFC_BIT_POWER]=UINT64_C(1)<<(diff&63);
    m[KFC_BIT_ADDRESS]=KFC_BITMAP+(diff>>6);
    return 1;
}


/* Keep the index off the ordinary scalar operation stack. */
__attribute__((noinline)) static int indexed_batch(cell *m, cell *v,bool adapt) {
    struct map_index ix;
    return batch(m,v,&ix,adapt);
}

static int insert_slot(cell *m, cell *v) {
    cell map=v[0], i=v[1], key=v[2];
    if (!table_valid(m,map) || !kfc_string(m,key)) return 0;
    cell d=m[map+1], k=m[map+3], t=m[map+4], n=m[t];
    if (i>=n || m[map+2]>=n || (m[t+1+i]!=0 && m[t+1+i]!=2)) return 0;
    if (!m[t+1+i]) ++m[map+5];
    ++m[map+2];
    m[t+1+i]=1; m[k+1+i]=key; m[d+1+i]=v[3];
    kfc_barrier(m,k+1+i,key);
    atomic_store_explicit(&buckets[hint_id(map,key)],(uint32_t)i+1,memory_order_relaxed);
    v[0]=0;
    return 1;
}

/* The canonical allocation may collect. Optimize the migration itself
 * even when the four blocks cannot be reserved without collection. */
static int migrate(cell *m) {
    cell fp=m[0], map=m[fp+1], fresh=m[fp+3];
    if (!table_valid(m,map) || !table_valid(m,fresh) ||
        m[fp+4] || m[fresh+5] || m[KFC_ROOTS]>KFC_ROOT_LIMIT-16) return 0;
    cell d=m[map+1], k=m[map+3], t=m[map+4], n=m[t];
    cell data=m[fresh+1], keys=m[fresh+3], tags=m[fresh+4], cap=m[tags];
    if (map==fresh || d==data || d==tags || k==keys || t==tags || t==data ||
        m[map+2]>=cap || (cap&(cap-1))) return 0;
    cell live=0;
    for (cell j=1;j<=cap;j++) if (m[tags+j]) return 0;
    for (cell i=1;i<=n;i++) {
        if (m[t+i]>2) return 0;
        if (m[t+i]==1) {
            if (!kfc_string(m,m[k+i])) return 0;
            ++live;
        }
    }
    if (live!=m[map+2]) return 0;
    cell last=0;
    for (cell i=1;i<=n;i++) {
        if (m[t+i]!=1) continue;
        last=m[k+i];
        cell j=hash_key(m,last)&(cap-1);
        while (m[tags+1+j]) j=(j+1)&(cap-1);
        m[tags+1+j]=1; m[keys+1+j]=last; m[data+1+j]=m[d+i];
        kfc_barrier(m,keys+1+j,last);
        atomic_store_explicit(&buckets[hint_id(map,last)],(uint32_t)j+1,memory_order_relaxed);
    }
    if (live) { m[fp+5]=last; m[fp+KFC_LOCAL_MASK]|=16; }
    m[fresh+2]=m[fresh+5]=live;
    m[fp+4]=m[1]=n;
    return 1;
}

#include "compact_strings.inc"
#include "bytes2914.inc"
#include "alloc2911.inc"

int kun24_collection(cell *m, cell *v, unsigned op) {
    if (op==128) return print_cells(m,v);
    if (op>=129 && op<=133) return byte_service(m,v,op);
    if (op>=140 && op<=159) return byte_service(m,v,op);
    if (op>=170 && op<=179) return byte_service(m,v,op);
    if (op>=80 && op<=85) return kun299_string(m,v,op);
    /* Leave a margin for the full path at the HCL recursion limit. */
    if (m[0]<KFC_FRAME_BASE || m[0]>=KFC_CALL_LIMIT) return 0;
    if (op==90 || op==91) return reserve_list(m,v,op==91);
    if (op==92 || op==93) return make_record(m,v,op==93);
    if (op==160 || op==161) return make_records(m,v,op==161);
    if (op==162 || op==163) return apply_records(m,v,op==163,true,false);
    if (op==182) return apply_records(m,v,true,true,true);
    if (op==180 || op==185) return hot_begin(m,v,op==185);
    if (op==184) return scoped_tail(m,v);
    if (op==181 || op==183) return hot_finish(m,v,op==181);
    if (op>=19 && op<=25) return repeat_value(m,v,op-7);
    if (op==MAP_BATCH) return batch(m,v,NULL,false);
    if (op==MAP_INDEX_BATCH || op==MAP_ADAPT_BATCH) return indexed_batch(m,v,op==MAP_ADAPT_BATCH);
    if (op==28) return insert_slot(m,v);
    if (op==29) return migrate(m);
    if (op==MAP_PUT || op==MAP_PUT_GROW || (op>=MAP_IADD && op<=MAP_XOR) ||
            (op>=MAP_GROW_BASE && op<=MAP_GROW_BASE+MAP_XOR-MAP_IADD)) {
        unsigned mode=op>=MAP_GROW_BASE ? op-MAP_GROW_BASE+MAP_IADD : op;
        if (mode==MAP_PUT_GROW) mode=MAP_PUT;
        uint32_t slot;
        if (!increment(m,v[0],v[1],mode,v[2],mode==MAP_PUT ? v[2] : v[3],
                       op>=MAP_PUT_GROW,&slot,NULL)) return 0;
        v[0]=0;
        return 1;
    }
    if (op==MAP_PROBE || op==MAP_GET || op==MAP_HAS || op==MAP_LEN) {
        const cell map=v[0];
        if (op==MAP_LEN) {
            if (map<FIRST || map>HEAP-6 || m[map]!=5) return 0;
            v[0]=m[map+2];
            return 1;
        }
        lookup p;
        if (!probe(m,map,v[1],&p)) return 0;
        const cell slot=p.slot;
        if (op==MAP_PROBE) { v[0]=slot-1; return 1; }
        const cell data=m[map+1];
        if (data<FIRST || !valid(m,data) || m[data]!=p.size) return 0;
        const cell tag=m[p.tags+slot];
        if (op==MAP_HAS) { v[0]=(tag==1); return 1; }
        v[0]=tag==1?m[data+slot]:v[2];
        return 1;
    }
    if (op==STRING_EQUAL) {
        if (!valid(m,v[0]) || !valid(m,v[1])) return 0;
        v[0]=equal(m,v[0],v[1]); return 1;
    }
    const cell q=v[0];
    if (q<FIRST || q>HEAP-3 || m[q]!=2) return 0;
    const cell data=m[q+1], used=m[q+2];
    if (data<FIRST || !valid(m,data) || used>m[data]) return 0;
    switch (op) {
    case LIST_LENGTH: v[0]=used; break;
    case LIST_PUSH:
        if (used==m[data]) return 0;
        m[data+1+used]=v[1]; kfc_barrier(m,data+1+used,v[1]); m[q+2]=used+1; v[0]=0; break;
    case LIST_GET:
        if (v[1]>=used) return 0;
        v[0]=m[data+1+v[1]]; break;
    case LIST_SET:
        if (v[1]>=used) return 0;
        m[data+1+v[1]]=v[2]; kfc_barrier(m,data+1+v[1],v[2]); v[0]=0; break;
    case LIST_POP:
        if (!used) return 0;
        v[0]=m[data+used]; m[data+used]=0; m[q+2]=used-1; break;
    default: return 0;
    }
    return 1;
}
