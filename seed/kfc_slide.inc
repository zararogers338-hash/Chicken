/* Full, non-recursive mark/slide on B-29 allocation pressure only.
 * The compiler sets KFC_GEN_SAFE only at verified user allocation calls
 * with no other words on the operand stack. Never rewrite ambiguous words.
 * All mark and forwarding state is private until complete preflight. */
__attribute__((used)) static const char kfc299_pressure_marker[]="KFC299_PRESSURE_V1";

enum { CANDIDATE=1, REACHABLE=2 };
struct slide {
    unsigned *target, *queue, count, before, end, moved;
    kfc_cell *m;
};

static bool slide_slot(struct slide *s,kfc_cell *cell,bool update) {
    kfc_cell p=*cell;
    if (!p || p==KFC_EMPTY_STRING) return true;
    if (p<KFC_FIRST_BLOCK+KFC_LENGTH_OFFSET_IN_CELLS || p>=s->end) return false;
    unsigned *entry=s->target+(p-KFC_FIRST_BLOCK);
    if (update) {
        /* Every slot visited here was checked during the dry run. */
        *cell=*entry;
    } else if (*entry==CANDIDATE) {
        *entry=REACHABLE;
        s->queue[s->count++]=(unsigned)p;
    } else if (*entry!=REACHABLE) return false;
    return true;
}

static bool slide_block(struct slide *s,unsigned p,bool update) {
    kfc_cell *m=s->m;
    if (m[p-4]==KFC_REFS) {
        for (unsigned i=1;i<=m[p];i++)
            if (!slide_slot(s,&m[p+i],update)) return false;
    } else if (m[p-4]==KFC_RECORD) {
        for (uint64_t mask=m[p-3];mask;mask&=mask-1)
            if (!slide_slot(s,&m[p+1+__builtin_ctzll(mask)],update)) return false;
    }
    return true;
}

static bool slide_roots(struct slide *s,kfc_cell *protect,bool update) {
    kfc_cell *m=s->m;
    unsigned frame=(unsigned)m[0];
    while (frame!=KFC_FRAME_BASE) {
        if (frame<KFC_FIRST_FRAME || frame>=KFC_MARK_LIMIT || m[frame]!=frame-KFC_FRAME_CELLS ||
            m[frame+KFC_LOCAL_MASK-1] || m[frame+KFC_LOCAL_MASK]>>63) return false;
        for (uint64_t mask=m[frame+KFC_LOCAL_MASK];mask;mask&=mask-1)
            if (!slide_slot(s,&m[frame+1+__builtin_ctzll(mask)],update)) return false;
        frame=(unsigned)m[frame];
    }
    for (unsigned i=0;i<m[KFC_ROOTS];i++)
        if (!slide_slot(s,&m[KFC_ROOT_BASE+i],update)) return false;
    return !protect || slide_slot(s,protect,update);
}

/* Validate the physical layout and build an index of exact object starts
 * independently of the guest bitmap. No marks are left behind on failure. */
static bool slide_plan(struct slide *s,kfc_cell *protect,unsigned request,unsigned *top) {
    kfc_cell *m=s->m;
    unsigned off=KFC_LENGTH_OFFSET_IN_CELLS;
    for (unsigned h=KFC_FIRST_BLOCK;h<s->end;h+=(unsigned)m[h])
        if (m[h+1]) s->target[h+off-KFC_FIRST_BLOCK]=CANDIDATE;
    if (!slide_roots(s,protect,false)) return false;
    for (unsigned k=0;k<s->count;k++)
        if (!slide_block(s,s->queue[k],false)) return false;

    unsigned dest=KFC_FIRST_BLOCK, previous=dest;
    for (unsigned h=KFC_FIRST_BLOCK;h<s->end;h+=(unsigned)m[h]) {
        unsigned *ptr=s->target+(h+off-KFC_FIRST_BLOCK);
        if (*ptr!=REACHABLE) continue;
        /* Do not compact if a plain sweep can already serve the request. */
        if (h-previous>=request) return false;
        previous=h+(unsigned)m[h];
        *ptr=dest+off;
        s->moved+=(h!=dest);
        dest+=KFC_HEADER_CELLS+(unsigned)m[h+off];
    }
    if (!s->moved || kfc_limit(m)-1-previous>=request ||
            kfc_limit(m)-1-dest<request) return false;
    *top=dest;
    return true;
}

static void slide_commit(struct slide *s,kfc_cell *protect,unsigned top) {
    kfc_cell *m=s->m;
    (void)slide_roots(s,protect,true);
    for (unsigned i=0;i<s->count;i++) (void)slide_block(s,s->queue[i],true);
    memset(m+KFC_BITMAP,0,(s->end-KFC_EMPTY_STRING+63)/64*sizeof *m);
    for (unsigned h=KFC_FIRST_BLOCK;h<s->end;) {
        unsigned span=(unsigned)m[h], p=h+KFC_LENGTH_OFFSET_IN_CELLS;
        unsigned ptr=s->target[p-KFC_FIRST_BLOCK];
        if (ptr>=KFC_FIRST_BLOCK) {
            unsigned n=KFC_HEADER_CELLS+(unsigned)m[p];
            unsigned new_h=ptr-KFC_LENGTH_OFFSET_IN_CELLS;
            memmove(m+new_h,m+h,n*sizeof *m);
            m[new_h]=n;
            unsigned bit=ptr-KFC_EMPTY_STRING;
            m[KFC_BITMAP+(bit>>6)]|=UINT64_C(1)<<(bit&63);
        }
        h+=span;
    }
    memset(m+KFC_BIN_FIRST,0,(KFC_BIN_HEAD+KFC_MAX_BIN+KFC_BIN_MAX_OFFSET_IN_CELLS+1-KFC_BIN_FIRST)*sizeof *m);
    m[KFC_FREE]=m[KFC_LAST_BIN]=0;
    m[KFC_BLOCKS]=s->count;
    m[KFC_CELLS]=top-KFC_FIRST_BLOCK;
    m[KFC_SWEPT]+=s->before-s->count;
    m[KFC_FRONTIER]=top;
    m[KFC_SINCE_GC]=0;
    m[KFC_CYCLES]++;
    m[KFC_AUTOS]++;
    m[KFC_CH_POLL]=KFC_CH_MIN_POLL;
}

static bool compact_request(struct kfc_arena *a,kfc_cell *v,unsigned flags) {
    unsigned op=flags&~(KFC_GEN_TRACE|KFC_GEN_ADAPT|KFC_GEN_FEEDBACK|KFC_GEN_POLICY|16384u);
    bool resize=op==KFC_RESIZE || op==KFC_GEN_RESIZE;
    bool g=op==KFC_GEN_ALLOC || op==KFC_GEN_RESIZE;
    if (!resize && op!=KFC_ALLOC && op!=KFC_GEN_ALLOC) return false;
    kfc_cell *m=a->m, len=v[resize?1:0];
    if (len>=KFC_LENGTH_LIMIT || len+KFC_HEADER_CELLS<kfc_limit(m)-m[KFC_FRONTIER] ||
        /* An interior nursery has its own cursor. Exhausting the global
         * tail alone must not start an old-heap scan for each young object. */
        (a->young && kun298_cards.top<=kun298_cards.limit &&
         len+KFC_HEADER_CELLS<=kun298_cards.limit-kun298_cards.top) ||
        m[KFC_CH_LIVE] || m[KFC_CH_MARKS] || !m[KFC_BLOCKS] ||
        m[KFC_BLOCKS]>(m[KFC_FRONTIER]-KFC_FIRST_BLOCK)/KFC_HEADER_CELLS ||
        m[0]<KFC_FIRST_FRAME) return false;
    uint64_t started=gc_clock(g && (flags&(KFC_GEN_TRACE|KFC_GEN_FEEDBACK)));
    if (!accounted_for(m,(unsigned)len+KFC_HEADER_CELLS)) return false;
    if (resize) {
        if (!kfc_live(m,v[0],KFC_SCALAR) && !kfc_live(m,v[0],KFC_REFS)) return false;
    } else if (v[1]<KFC_SCALAR || v[1]>KFC_RECORD || v[2]>UINT32_MAX || v[3] ||
               (v[1]==KFC_RECORD && len<32 && v[2]>>len)) return false;
    struct slide s={.m=m,.end=(unsigned)m[KFC_FRONTIER],.before=(unsigned)m[KFC_BLOCKS]};
    size_t cells=s.end-KFC_FIRST_BLOCK;
    s.target=calloc(cells+s.before,sizeof(unsigned));
    if (!s.target) return false;
    s.queue=s.target+cells;
    unsigned top=0, old=0;
    kfc_cell *protect=resize ? v : NULL;
    if (!slide_plan(&s,protect,(unsigned)len+KFC_HEADER_CELLS,&top)) {
        free(s.target);
        return false;
    }
    if (g && kfc_young(m))
        for (unsigned j=0;j<s.count;j++)
            old+=s.queue[j]<kun298_cards.base || s.queue[j]>=kun298_cards.top;
    slide_commit(&s,protect,top);
    free(s.target);
    kun298_cards.base=0;
    kun298_cards.reserved_end=0;
    /* Space for the request was proven before relocation. Allocate into
     * the packed tail, zeroing retired content under the original high mark. */
    *a=(struct kfc_arena){.m=m,.next=top};
    int done=direct_alloc(a,v,resize);
    if (g && reindex(m)) open_nursery(m,(unsigned)m[KFC_FRONTIER],0,0);
    if (g) {
        gc_finish(started,0,true);
        if (flags&KFC_GEN_TRACE) {
            /* The requested block has already been published and is not a survivor. */
            report_cycle(m,"major",old,s.count-old,s.before-s.count,&(struct census){.moved=s.moved});
        }
    }
    return done!=0;
}
