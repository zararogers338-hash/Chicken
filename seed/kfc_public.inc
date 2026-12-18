/* Exact public observations for B-29. The compiler selects this policy for
 * the entire unit, before the first allocation. Reads remain ordinary reads.
 * Keep the public free-list order, never introduce a nursery boundary, and
 * use a full graph trace at the guest's original budget. */
__attribute__((used)) static const char public_capability[]="KFC2911_PUBLIC_V1";

static void public_event(const kfc_cell *m,unsigned pending,unsigned native) {
    char line[288];
    int n=snprintf(line,sizeof line,
        "KFC3 major cycle=%llu public=1 native_mark=%u blocks=%llu cells=%llu"
        " peak=%llu arena=%llu swept=%llu autos=%llu\n",
        (unsigned long long)(m[KFC_CYCLES]+pending),native,
        (unsigned long long)m[KFC_BLOCKS],(unsigned long long)m[KFC_CELLS],
        (unsigned long long)m[KFC_PEAK],(unsigned long long)(m[KFC_FRONTIER]-KFC_FIRST_BLOCK),
        (unsigned long long)m[KFC_SWEPT],(unsigned long long)m[KFC_AUTOS]);
    if (n>0 && (size_t)n<sizeof line) {
        ssize_t ignored=write(STDERR_FILENO,line,(size_t)n);
        (void)ignored;
    }
}

static bool public_mark(struct kfc_arena *a,kfc_cell protect) {
    kfc_cell *m=a->m;
    if (m[KFC_CH_LIVE] || m[KFC_CH_MARKS] || m[0]<KFC_FIRST_FRAME ||
        !accounted(m)) return false;
    struct roots r={.n=0};
    if (!trace(m,&r,protect)) {
        while (r.n) m[r.work[--r.n]-1]=0;
        return false;
    }
    sweep_validated(a);
    m[KFC_SINCE_GC]=0;
    m[KFC_AUTOS]++;
    m[KFC_CYCLES]++;
    m[KFC_CH_POLL]=KFC_CH_MIN_POLL;
    return true;
}

static int public_heap(struct kfc_arena *a,kfc_cell *v,unsigned flags) {
    kfc_cell *m=a->m;
    unsigned op=flags&~(KFC_GEN_TRACE|KFC_GEN_PUBLIC|KFC_GEN_SAFE);
    bool verbose=(flags&KFC_GEN_TRACE)!=0;
    if (a->young) return 0; /* Mixed runtimes must return to the checked path. */
    if (op==KFC_GEN_SWEEP) {
        /* Feed has already completed marking and owns the final increment. */
        if (!direct_sweep(a)) return 0;
        if (verbose) public_event(m,1,0);
        return 1;
    }
    bool resize=op==KFC_GEN_RESIZE;
    if (op!=KFC_GEN_ALLOC && !resize) return 0;
    kfc_cell len=v[resize?1:0];
    if (len>=KFC_LENGTH_LIMIT) return 0;
    if (resize) {
        if (!kfc_live(m,v[0],KFC_SCALAR) && !kfc_live(m,v[0],KFC_REFS)) return 0;
    } else if (!v[1] || v[1]>5 || v[2]>UINT32_MAX) return 0;
    if ((flags&KFC_GEN_SAFE) && compact_request(a,v,resize?KFC_RESIZE:KFC_ALLOC)) {
        if (verbose) public_event(m,0,1);
        return 1;
    }
    kfc_cell budget=m[KFC_STEP]?m[KFC_STEP]:KFC_DEFAULT_STEP;
    if (m[KFC_SINCE_GC]>=budget) {
        /* If the request might still fail, let Feed retain its one-try
         * pressure guard. No counter may be incremented for a failed probe. */
        if (len+KFC_HEADER_CELLS>=kfc_limit(m)-m[KFC_FRONTIER] ||
            !public_mark(a,resize?v[0]:0)) return 0;
        if (verbose) public_event(m,0,1);
        *a=(struct kfc_arena){.m=m,.next=(unsigned)m[KFC_FRONTIER]};
    }
    return direct_alloc(a,v,resize);
}
