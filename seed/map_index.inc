/* A non-owning, non-collecting dictionary index. The public guest table
 * retains linear probing in the original hash order. The local index maps
 * mixed full hashes to candidate guest slots and separately finds free
 * slots 64 at a time. No key or address outlives this native activation. */
__attribute__((used)) static const char index_abi[]="KUN2910_MAP_INDEX_V1";
enum { MAP_INDEX_BATCH=30, INDEX_CAP=4096, INDEX_BITS=13, INDEX_BUCKETS=1<<INDEX_BITS };
struct map_index {
    uint64_t used[INDEX_CAP/64];
    uint32_t hash[INDEX_CAP];
    uint16_t slots[INDEX_BUCKETS];   /* one-based public bucket numbers */
    uint32_t prior[INDEX_CAP/2];   /* stable hashes through a doubling */
    unsigned cap;
    uint32_t *identity;
};

static inline unsigned index_home(uint32_t h) {
    return (h*UINT32_C(2654435761))>>(32-INDEX_BITS);
}
static inline unsigned index_next(unsigned id) {
    return (id+1)&(INDEX_BUCKETS-1);
}
static inline void index_store(struct map_index *ix,unsigned id,unsigned slot,uint32_t h) {
    ix->slots[id]=(uint16_t)slot;
    ix->hash[slot-1]=h;
    ix->used[(slot-1)>>6]|=UINT64_C(1)<<((slot-1)&63);
}
static inline void index_add(struct map_index *ix,unsigned slot,uint32_t h) {
    unsigned id=index_home(h);
    while (ix->slots[id]) id=index_next(id);
    index_store(ix,id,slot,h);
}
static void index_clear(struct map_index *ix,unsigned cap) {
    ix->cap=cap>=4 && cap<=INDEX_CAP ? cap : 0;
    if (ix->cap) {
        memset(ix->slots,0,sizeof ix->slots);
        memset(ix->used,0,((cap+63)>>6)*sizeof ix->used[0]);
    }
}
/* No tombstones. Search the suffix of the home word, subsequent words
 * modulo capacity, then the prefix on wrap. Each nonempty search has a
 * zero bit in range. Capacities below 64 need an explicit end mask. */
static inline unsigned index_hole(const struct map_index *ix,uint32_t h) {
    unsigned pos=h&(ix->cap-1),word=pos>>6;
    uint64_t freebits=~ix->used[word];
    if (ix->cap<64) freebits&=(UINT64_C(1)<<ix->cap)-1;
    uint64_t avail=freebits&(UINT64_MAX<<(pos&63));
    if (!avail && ix->cap<=64) avail=freebits;
    while (!avail) {
        word=(word+1)&((ix->cap-1)>>6);
        avail=~ix->used[word];
    }
    return 1+64*word+(unsigned)__builtin_ctzll(avail);
}

static void index_open(struct map_index *ix,const cell *m,cell map) {
    unsigned cap=(unsigned)m[m[map+3]];
    ix->cap=0;
    if (cap<4 || cap>INDEX_CAP || (cap&(cap-1)) || m[map+2]!=m[map+5] || m[map+2]>=cap) return;
    index_clear(ix,cap);
    unsigned count=0;
    for (unsigned slot=1;slot<=cap;slot++) {
        cell tag=m[m[map+4]+slot];
        if (!tag) continue;
        cell key=m[m[map+3]+slot];
        if (tag!=1 || !kfc_string(m,key)) { ix->cap=0; return; }
        index_add(ix,slot,hash_key(m,key));
        count++;
    }
    if (count!=m[map+2]) ix->cap=0;
}

/* Each probe in this path has checked the complete key and validated the
 * immutable table in this batch. Fingerprints always require byte equality. */
static void index_probe(struct map_index *ix,const cell *m,cell map,cell key,
                        lookup *p,unsigned *candidate,uint32_t *hash) {
    p->size=ix->cap;
    p->tags=m[map+4];
    p->keys=m[map+3];
    p->hint=&buckets[hint_id(map,key)];
    uint32_t h=hash_key(m,key);
    unsigned id=index_home(h);
    for (;ix->slots[id];id=index_next(id)) {
        unsigned slot=ix->slots[id];
        if (ix->hash[slot-1]==h && equal(m,m[p->keys+slot],key)) {
            p->slot=slot;
            return;
        }
    }
    *candidate=id;
    *hash=h;
    p->slot=index_hole(ix,h);
}
