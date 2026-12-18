/* System-only configuration and page reclamation. The heap is an existing
 * private BSS reservation. Dropping full pages never moves guest addresses.
 * Do not discard memory supplied to standalone C callers by a test host. */
#if KFC_ABI_VERSION == 4
#include <sys/mman.h>
#include <stdio.h>
#include <unistd.h>
static kfc_cell *process_heap;
extern int madvise(void *,size_t,int);
#endif

void kun2916_heap_start(kfc_cell *m, char **env, unsigned wide) {
#if KFC_ABI_VERSION == 4
    process_heap=m;
    /* Absent on older hosts. The same CHV1 selects its low bitmap and
     * stops at 24 MiB if this capability was never installed. */
    if (wide) m[KFC_WIDE_OFFSET]=KFC_BITMAP-3670016u;
    for (;env && *env;++env) {
        if (!strcmp(*env,"KUN_KFC_HEAP=fixed")) m[KFC_FIXED]=1;
        else if (wide && !strcmp(*env,"KUN_KFC_HEAP=preview15")) m[KFC_COMPAT]=1;
        else if (!strcmp(*env,"KUN_KFC_HEAP_TRACE=1")) m[KFC_TRACE_HEAP]=1;
    }
#else
    (void)m; (void)env; (void)wide;
#endif
}

static void drop_free_tail(kfc_cell *m,unsigned first,unsigned end) {
#if KFC_ABI_VERSION == 4
    if (m!=process_heap || first>=end || end>kfc_limit(m) || !m[KFC_CAPACITY] ||
        end-first<32768) return;
    /* Linux x86-64 base pages. Exclude both partially shared end pages. */
    uintptr_t lo=((uintptr_t)(m+first)+4095u)&~(uintptr_t)4095;
    uintptr_t hi=(uintptr_t)(m+end)&~(uintptr_t)4095;
    if (hi<=lo) return;
    int rc=madvise((void *)lo,hi-lo,4 /* MADV_DONTNEED */);
    if (m[KFC_TRACE_HEAP]) {
        char line[112];
        int n=snprintf(line,sizeof line,"KFC heap trim advised_bytes=%zu status=%s\n",
                       (size_t)(hi-lo),rc?"retained":"released");
        if (n>0 && (size_t)n<sizeof line) {
            ssize_t sent=write(2,line,(size_t)n);
            (void)sent;
        }
    }
#else
    (void)m; (void)first; (void)end;
#endif
}
