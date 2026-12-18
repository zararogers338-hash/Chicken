/* Only used inside one verified native batch. A 19-bit offset and a
 * 13-bit one-based slot fit in one word. Zero is never a valid slot.
 * Nothing here owns a root or survives return to a guest instruction. */
__attribute__((used)) static const char adapt_abi[]="KUN2912_MAP_ADAPT_V1";
enum { MAP_ADAPT_BATCH=31, ID_MASK=8191, ID_WORDS=8192 };
_Static_assert(INDEX_CAP<=8191,
               "packed map identity layout");

static inline unsigned identity_index(cell key) {
    return ((unsigned)key>>3)&ID_MASK;
}

static inline void identity_set(uint32_t *memo,cell key,unsigned slot) {
    /* Large heaps can exceed the packed identity. Never truncate or
     * alias the high bits: the normal content probe remains exact. */
#if KFC_HEAP_END - KFC_EMPTY_STRING > (1 << 19)
    if (key-KFC_EMPTY_STRING >= (1u<<19)) return;
#endif
    unsigned pos=identity_index(key);
    uint32_t pair=((uint32_t)(key-KFC_EMPTY_STRING)<<13)|slot;
    if (memo[pos] && (memo[pos]>>13)+KFC_EMPTY_STRING!=key)
        pos=((uint32_t)key*2654435761u)>>19;
    memo[pos]=pair;
}

static inline unsigned identity_slot(const uint32_t *memo,cell key) {
#if KFC_HEAP_END - KFC_EMPTY_STRING > (1 << 19)
    if (key-KFC_EMPTY_STRING >= (1u<<19)) return 0;
#endif
    uint32_t pair=memo[identity_index(key)];
    if ((pair>>13)+KFC_EMPTY_STRING==key) return pair&ID_MASK;
    pair=memo[((uint32_t)key*2654435761u)>>19];
    return (pair>>13)+KFC_EMPTY_STRING==key ? pair&ID_MASK : 0;
}
