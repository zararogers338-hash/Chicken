/* Kun 0.27: bounded, synchronous CPU kernels. Build baseline (no -march=native)
 * with -ffp-contract=off -fno-tree-vectorize. Only AVX2 functions use YMM.
 * There is no dependency on ELF constructors or external thread libraries beyond POSIX threads. */
#define _GNU_SOURCE
#include "kernels27.h"
#include <limits.h>
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <string.h>

#if defined(__x86_64__) && defined(__GNUC__)
#include <cpuid.h>
#include <immintrin.h>
#define K27_AVX2 __attribute__((target("avx2")))
#endif

enum { MAX_JOBS = 32, MAX_PARTS = 256, TILE = 32, PANEL_N = 64, PANEL_K = 128 };

int k27_lanes(void) {
#ifdef K27_AVX2
    /* The VM may use a direct _start entry. Do not rely on a constructor
     * having populated the compiler's CPU-feature globals. */
    unsigned a, b, c, d;
    if (!__get_cpuid(1, &a, &b, &c, &d) ||
        !(c & bit_AVX) || !(c & bit_OSXSAVE)) return 1;
    __asm__ volatile ("xgetbv" : "=a"(a), "=d"(d) : "c"(0));
    if ((a & 6) == 6 && __get_cpuid_count(7, 0, &a, &b, &c, &d) &&
        (b & bit_AVX2)) return 4;
#endif
    return 1;
}

int k27_cores(void) {
    cpu_set_t allowed;
    if (sched_getaffinity(0, sizeof allowed, &allowed) != 0) return 1;
    int n = CPU_COUNT(&allowed);
    return n < 1 ? 1 : n > MAX_JOBS ? MAX_JOBS : n;
}

static size_t smaller(size_t a, size_t b) { return a < b ? a : b; }

/* Partition without forming a potentially overflowing count * rank. */
static size_t split(size_t count, size_t rank, size_t parts) {
    return (count / parts) * rank + smaller(count % parts, rank);
}

struct task {
    const double *a, *b;
    double *out;
    size_t m, k, n, len, parts;
    double x, y;
    int op, simd;
    double totals[MAX_PARTS];
};

struct job {
    struct task *task;
    size_t first, last;
    int bad;
};

static void elements(const struct task *t, size_t i, size_t end) {
    const double *a = t->a, *b = t->b;
    double *out = t->out;
    switch (t->op) {
        case K27_FILL:   for (; i < end; ++i) out[i] = t->x; break;
        case K27_RANGE:  for (; i < end; ++i) out[i] = t->x + t->y * (double)i; break;
        case K27_ADD:    for (; i < end; ++i) out[i] = a[i] + b[i]; break;
        case K27_SUB:    for (; i < end; ++i) out[i] = a[i] - b[i]; break;
        case K27_MUL:    for (; i < end; ++i) out[i] = a[i] * b[i]; break;
        case K27_SCALE:  for (; i < end; ++i) out[i] = a[i] * t->x; break;
        case K27_AFFINE: for (; i < end; ++i) out[i] = a[i] * t->x + t->y; break;
        case K27_DIV:    for (; i < end; ++i) out[i] = a[i] / b[i]; break;
    }
}

#ifdef K27_AVX2
K27_AVX2 static void elements4(const struct task *t, size_t i, size_t end) {
    const double *a = t->a, *b = t->b;
    const __m256d x = _mm256_set1_pd(t->x), y = _mm256_set1_pd(t->y);
    __m256d index = _mm256_setr_pd((double)i, (double)(i+1), (double)(i+2), (double)(i+3));
    const __m256d step = _mm256_set1_pd(4.0);
    const size_t stop = end - (end - i) % 4;
    /* Keep the operation dispatch outside the vector loop. */
#define STORE4(expr) for (; i < stop; i += 4) _mm256_storeu_pd(t->out+i, (expr))
#define A4 _mm256_loadu_pd(a+i)
#define B4 _mm256_loadu_pd(b+i)
    switch (t->op) {
        case K27_FILL: STORE4(x); break;
        case K27_RANGE:
            for (; i < stop; i += 4) {
                _mm256_storeu_pd(t->out+i, _mm256_add_pd(x, _mm256_mul_pd(y, index)));
                index = _mm256_add_pd(index, step);
            }
            break;
        case K27_ADD: STORE4(_mm256_add_pd(A4, B4)); break;
        case K27_SUB: STORE4(_mm256_sub_pd(A4, B4)); break;
        case K27_MUL: STORE4(_mm256_mul_pd(A4, B4)); break;
        case K27_DIV: STORE4(_mm256_div_pd(A4, B4)); break;
        case K27_SCALE: STORE4(_mm256_mul_pd(A4, x)); break;
        case K27_AFFINE: STORE4(_mm256_add_pd(_mm256_mul_pd(A4, x), y)); break;
    }
#undef A4
#undef B4
#undef STORE4
    if (i < end) elements(t, i, end);
}

K27_AVX2 static void reduce16(const struct task *t, double *acc, size_t lo, size_t hi) {
    __m256d sums[4] = {0};
    for (size_t i = lo; i < hi; i += 16) {
        for (int j = 0; j < 4; ++j) {
            __m256d v = _mm256_loadu_pd(t->a + i + 4*j);
            if (t->op == K27_DOT) v = _mm256_mul_pd(v, _mm256_loadu_pd(t->b + i + 4*j));
            sums[j] = _mm256_add_pd(sums[j], v);
        }
    }
    for (int j = 0; j < 4; ++j) _mm256_storeu_pd(acc + 4*j, sums[j]);
}
#endif

/* A fixed partition and fixed addition tree keep round-off independent of
 * task scheduling, including when creation of a helper thread fails. */
static double reduce(const struct task *t, size_t lo, size_t hi) {
    double acc[16] = {0};
    size_t i = lo;
#ifdef K27_AVX2
    if (t->simd && hi - lo >= 16) {
        i = hi - (hi - lo) % 16;
        reduce16(t, acc, lo, i);
    }
#endif
    for (; i < hi; ++i) {
        double v = t->a[i];
        if (t->op == K27_DOT) v *= t->b[i];
        acc[(i - lo) % 16] += v;
    }
    for (int width = 8; width > 0; width /= 2)
        for (int j = 0; j < width; ++j) acc[j] += acc[j+width];
    return acc[0];
}

#ifdef K27_AVX2
K27_AVX2 static void transpose4(const struct task *t, size_t i, size_t j) {
    const double *a = t->a + i*t->k + j;
    double *d = t->out + j*t->m + i;
    __m256d r0 = _mm256_loadu_pd(a), r1 = _mm256_loadu_pd(a + t->k);
    __m256d r2 = _mm256_loadu_pd(a + 2*t->k), r3 = _mm256_loadu_pd(a + 3*t->k);
    __m256d t0 = _mm256_unpacklo_pd(r0, r1), t1 = _mm256_unpackhi_pd(r0, r1);
    __m256d t2 = _mm256_unpacklo_pd(r2, r3), t3 = _mm256_unpackhi_pd(r2, r3);
    _mm256_storeu_pd(d,          _mm256_permute2f128_pd(t0,t2,0x20));
    _mm256_storeu_pd(d + t->m,   _mm256_permute2f128_pd(t1,t3,0x20));
    _mm256_storeu_pd(d + 2*t->m, _mm256_permute2f128_pd(t0,t2,0x31));
    _mm256_storeu_pd(d + 3*t->m, _mm256_permute2f128_pd(t1,t3,0x31));
}
#endif

static void transpose(const struct task *t, size_t lo, size_t hi) {
    for (size_t ii = lo; ii < hi; ii += TILE) {
        size_t ie = smaller(ii + TILE, hi);
        for (size_t jj = 0; jj < t->k; jj += TILE) {
            size_t je = smaller(jj + TILE, t->k);
            size_t i = ii;
#ifdef K27_AVX2
            if (t->simd) {
                for (; i + 4 <= ie; i += 4) {
                    size_t j = jj;
                    for (; j + 4 <= je; j += 4) transpose4(t,i,j);
                    for (; j < je; ++j)
                        for (size_t r = i; r < i+4; ++r)
                            t->out[j*t->m + r] = t->a[r*t->k + j];
                }
            }
#endif
            for (; i < ie; ++i)
                for (size_t j = jj; j < je; ++j)
                    t->out[j*t->m + i] = t->a[i*t->k + j];
        }
    }
}

/* Scalar fallback and unpadded right edge. Each worker owns complete output
 * rows. Always accumulate in increasing p to match the AVX2 path. */
static void multiply(const struct task *t, size_t lo, size_t hi, size_t first_col) {
    size_t n = t->n, k = t->k;
    for (size_t i = lo; i < hi; ++i)
        memset(t->out + i*n + first_col, 0, (n-first_col)*sizeof(double));
    for (size_t j0 = first_col; j0 < n; j0 += PANEL_N) {
        size_t je = smaller(j0 + PANEL_N, n);
        for (size_t p0 = 0; p0 < k; p0 += PANEL_K) {
            size_t pe = smaller(p0 + PANEL_K, k);
            for (size_t i = lo; i < hi; ++i) {
                double *row = t->out + i*n;
                for (size_t p = p0; p < pe; ++p) {
                    double v = t->a[i*k + p];
                    const double *src = t->b + p*n;
                    for (size_t j = j0; j < je; ++j) row[j] += v * src[j];
                }
            }
        }
    }
}

#ifdef K27_AVX2
/* Pack a panel of B by eight-column strips. A 4x8 output tile remains in
 * registers through the inner loop. No arithmetic on padded elements. */
K27_AVX2 static void multiply4(const struct task *t, size_t lo, size_t hi) {
    const size_t n = t->n, k = t->k;
    const size_t width = n - n % 8;
    _Alignas(32) double packed[PANEL_K * PANEL_N];
    for (size_t j0 = 0; j0 < width; j0 += PANEL_N) {
        size_t cols = smaller(PANEL_N, width - j0);
        for (size_t p0 = 0; p0 < k; p0 += PANEL_K) {
            size_t depth = smaller(PANEL_K, k - p0);
            for (size_t j = 0; j < cols; j += 8)
                for (size_t p = 0; p < depth; ++p) {
                    double *bp = packed + j*depth + p*8;
                    const double *src = t->b + (p0+p)*n + j0 + j;
                    _mm256_store_pd(bp, _mm256_loadu_pd(src));
                    _mm256_store_pd(bp+4, _mm256_loadu_pd(src+4));
                }
            size_t i = lo;
            for (; i + 4 <= hi; i += 4) {
                const double *a = t->a + i*k + p0;
                for (size_t j = 0; j < cols; j += 8) {
                    double *c = t->out + i*n + j0 + j;
                    __m256d u[4], v[4];
                    for (int r = 0; r < 4; ++r) {
                        u[r] = p0 ? _mm256_loadu_pd(c+r*n) : _mm256_setzero_pd();
                        v[r] = p0 ? _mm256_loadu_pd(c+r*n+4) : _mm256_setzero_pd();
                    }
                    const double *bp = packed + j*depth;
                    for (size_t p = 0; p < depth; ++p) {
                        __m256d left = _mm256_load_pd(bp + p*8);
                        __m256d right = _mm256_load_pd(bp + p*8+4);
                        for (int r = 0; r < 4; ++r) {
                            __m256d ar = _mm256_broadcast_sd(a+r*k+p);
                            u[r] = _mm256_add_pd(u[r], _mm256_mul_pd(ar,left));
                            v[r] = _mm256_add_pd(v[r], _mm256_mul_pd(ar,right));
                        }
                    }
                    for (int r = 0; r < 4; ++r) {
                        _mm256_storeu_pd(c+r*n, u[r]);
                        _mm256_storeu_pd(c+r*n+4, v[r]);
                    }
                }
            }
            for (; i < hi; ++i) {
                for (size_t j = 0; j < cols; j += 8) {
                    double *c = t->out + i*n + j0 + j;
                    __m256d u = p0 ? _mm256_loadu_pd(c) : _mm256_setzero_pd();
                    __m256d v = p0 ? _mm256_loadu_pd(c+4) : _mm256_setzero_pd();
                    const double *bp = packed + j*depth;
                    for (size_t p = 0; p < depth; ++p) {
                        __m256d ar = _mm256_broadcast_sd(t->a+i*k+p0+p);
                        u = _mm256_add_pd(u, _mm256_mul_pd(ar,_mm256_load_pd(bp+p*8)));
                        v = _mm256_add_pd(v, _mm256_mul_pd(ar,_mm256_load_pd(bp+p*8+4)));
                    }
                    _mm256_storeu_pd(c,u);
                    _mm256_storeu_pd(c+4,v);
                }
            }
        }
    }
    size_t j = width;
    if (j + 4 <= n) {
        for (size_t i = lo; i < hi; ++i) {
            __m256d sum = _mm256_setzero_pd();
            for (size_t p = 0; p < k; ++p) {
                __m256d v = _mm256_broadcast_sd(t->a+i*k+p);
                sum = _mm256_add_pd(sum, _mm256_mul_pd(v,_mm256_loadu_pd(t->b+p*n+j)));
            }
            _mm256_storeu_pd(t->out+i*n+j, sum);
        }
        j += 4;
    }
    if (j < n) multiply(t, lo, hi, j);
}
#endif

static void compute(struct job *j) {
    struct task *t = j->task;
    size_t lo = j->first, hi = j->last;
    switch (t->op) {
        case K27_SUM: case K27_DOT:
            for (size_t i = lo; i < hi; ++i)
                t->totals[i] = reduce(t, split(t->len,i,t->parts),
                                        split(t->len,i+1,t->parts));
            break;
        case K27_TRANSPOSE: transpose(t,lo,hi); break;
        case K27_MATMUL:
#ifdef K27_AVX2
            if (t->simd && t->n >= 4) { multiply4(t,lo,hi); break; }
#endif
            multiply(t,lo,hi,0);
            break;
        default:
#ifdef K27_AVX2
            if (t->simd) { elements4(t,lo,hi); break; }
#endif
            elements(t,lo,hi);
    }
}

/* Inputs are finite. On x86-64 every arithmetic path uses SSE2/AVX, so
 * check each thread's sticky flags instead of rereading the entire result.
 * Restore the calling thread's environment, including pre-existing flags. */
#ifdef K27_AVX2
typedef unsigned fp_state;
#define K27_FAULTS (_MM_EXCEPT_INVALID | _MM_EXCEPT_DIV_ZERO | _MM_EXCEPT_OVERFLOW)
static void fp_begin(fp_state *state) {
    *state = _mm_getcsr();
    _mm_setcsr((*state | _MM_MASK_MASK) & ~_MM_EXCEPT_MASK);
    __asm__ volatile ("" ::: "memory");
}
static int fp_end(const fp_state *state) {
    __asm__ volatile ("" ::: "memory");
    unsigned status = _mm_getcsr();
    _mm_setcsr(*state);
    return (status & K27_FAULTS) != 0;
}
#else
#include <fenv.h>
typedef fenv_t fp_state;
static void fp_begin(fp_state *state) { feholdexcept(state); }
static int fp_end(const fp_state *state) {
    int status = fetestexcept(FE_INVALID | FE_DIVBYZERO | FE_OVERFLOW);
    fesetenv(state);
    return status != 0;
}
#endif

static void *worker(void *arg) {
    struct job *j = arg;
    fp_state saved;
    fp_begin(&saved);
    compute(j);
    j->bad = fp_end(&saved);
    return NULL;
}

/* Kun issues one request at a time. The caller computes part zero and
 * synchronizes before returning a matrix to the guest. Workers wait on a
 * condition variable, never spin and never keep a pointer into a finished
 * call. Only this service's calling thread creates or retires workers. */
static pthread_mutex_t gate = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t ready = PTHREAD_COND_INITIALIZER;
static pthread_cond_t done = PTHREAD_COND_INITIALIZER;
static struct helper {
    pthread_t thread;
    struct job *job;
    int stop;
} helpers[MAX_JOBS-1];
static size_t count, pending;
static cpu_set_t pool_mask;

static void *serve(void *arg) {
    struct helper *h=arg;
    pthread_mutex_lock(&gate);
    for (;;) {
        while (!h->job && !h->stop) pthread_cond_wait(&ready,&gate);
        if (h->stop) break;
        struct job *j=h->job;
        pthread_mutex_unlock(&gate);
        worker(j);
        pthread_mutex_lock(&gate);
        h->job=NULL;
        if (!--pending) pthread_cond_signal(&done);
    }
    pthread_mutex_unlock(&gate);
    return NULL;
}

/* Called between synchronous requests, including immediately before the
 * runtime's raw fork, so a child never inherits waiting helper threads. */
void k27_pause(void) {
    if (!count) return;
    pthread_mutex_lock(&gate);
    for (size_t i=0;i<count;i++) helpers[i].stop=1;
    pthread_cond_broadcast(&ready);
    pthread_mutex_unlock(&gate);
    for (size_t i=0;i<count;i++) pthread_join(helpers[i].thread,NULL);
    count=0;
}

static size_t dispatch(struct job *blocks, size_t jobs) {
    if (jobs==1) { worker(blocks); return 1; }
    cpu_set_t current;
    if (sched_getaffinity(0,sizeof current,&current)!=0) {
        for (size_t i=0;i<jobs;i++) worker(blocks+i);
        return 1;
    }
    if (count && !CPU_EQUAL(&pool_mask,&current)) k27_pause();
    pool_mask=current;
    while (count+1<jobs) {
        struct helper *h=helpers+count;
        h->job=NULL;
        h->stop=0;
        if (pthread_create(&h->thread,NULL,serve,h)!=0) break;
        ++count;
    }
    size_t active=smaller(count,jobs-1);
    pthread_mutex_lock(&gate);
    pending=active;
    for (size_t i=0;i<active;i++) helpers[i].job=blocks+i+1;
    pthread_cond_broadcast(&ready);
    pthread_mutex_unlock(&gate);
    worker(blocks);
    for (size_t i=active+1;i<jobs;i++) worker(blocks+i);
    pthread_mutex_lock(&gate);
    while (pending) pthread_cond_wait(&done,&gate);
    pthread_mutex_unlock(&gate);
    return active+1;
}

int k27_run(int op, double *out, const double *a, const double *b,
            size_t m, size_t k, size_t n, double x, double y,
            int threads, int vector) {
    size_t limit = (size_t)PTRDIFF_MAX / sizeof(double);
    if (op < K27_FILL || op > K27_DIV || threads < 1 || threads > MAX_JOBS ||
        (vector != 0 && vector != 1) || !out || out == a || out == b ||
        !m || !k || m > limit/k || (op > K27_RANGE && !a)) return -1;
    if (!b && ((op >= K27_ADD && op <= K27_MUL) || op == K27_DOT ||
               op == K27_MATMUL || op == K27_DIV)) return -1;
    if (op == K27_MATMUL && (!n || m > limit/n || k > limit/n)) return -1;
    struct task t;
    t.a = a; t.b = b; t.out = out; t.x = x; t.y = y;
    t.m = m; t.k = k; t.n = n; t.len = m*k; t.op = op;
    t.simd = vector && k27_lanes() == 4;
    t.parts = smaller(MAX_PARTS, (t.len+4095)/4096);
    int reduction = op == K27_SUM || op == K27_DOT;
    size_t units = reduction ? t.parts : op == K27_MATMUL || op == K27_TRANSPOSE ? m : t.len;
    size_t jobs = smaller((size_t)threads, units);
    /* Keep tiny operations on the caller. Saturate work estimates before
     * multiplying by n so dimensions cannot wrap the scheduler's counters. */
    size_t grain = op == K27_MATMUL ? 131072 : 32768;
    size_t work = smaller(t.len, grain*MAX_JOBS);
    if (op == K27_MATMUL) work *= smaller(n, grain*MAX_JOBS);
    jobs = smaller(jobs, (work + grain - 1)/grain);
    if (jobs > 1) jobs = smaller(jobs, (size_t)k27_cores());

    struct job blocks[MAX_JOBS];
    for (size_t i = 0; i < jobs; ++i)
        blocks[i] = (struct job){&t, split(units,i,jobs), split(units,i+1,jobs), 0};
    size_t used = dispatch(blocks,jobs);
    for (size_t i = 0; i < jobs; ++i) if (blocks[i].bad) return -2;
    if (reduction) {
        fp_state saved;
        fp_begin(&saved);
        double sum = 0;
        for (size_t i = 0; i < t.parts; ++i) sum += t.totals[i];
        out[0] = sum;
        if (fp_end(&saved)) return -2;
    }
    return (int)used;
}
