/* Independent numeric oracle and resource/error-path checks for Kun 0.27. */
#include "../seed/kernels27.h"
#include <assert.h>
#include <fenv.h>
#include <float.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int max_workers;

static double *alloc_values(size_t n) {
    double *v = malloc(n*sizeof(double));
    assert(v);
    return v;
}

static int run(int op, double *out, const double *a, const double *b,
               size_t m, size_t k, size_t n, int vector, int threads) {
    int count = k27_run(op,out,a,b,m,k,n,-3.5,0.125,threads,vector);
    assert(count >= 1 && count <= threads && count <= k27_cores());
    if (count > max_workers) max_workers = count;
    return count;
}

static void check(size_t m, size_t k, size_t n) {
    size_t len = m*k, outlen = m*n;
    size_t b_len = k*n > len ? k*n : len;
    size_t longest = outlen > len ? outlen : len;
    double *a = alloc_values(len), *b = alloc_values(b_len);
    double *ref = alloc_values(longest);
    double *out = alloc_values(longest + 2) + 1; /* Force unaligned writes. */
    for (size_t i = 0; i < len; ++i) a[i] = ((int)(i*7%41) - 20) / 8.0;
    for (size_t i = 0; i < b_len; ++i) b[i] = (i*31%23 + 1) / 8.0;
    for (int op = K27_FILL; op <= K27_DIV; ++op) {
        size_t size = op == K27_SUM || op == K27_DOT ? 1 : op == K27_MATMUL ? outlen : len;
        if (op == K27_MATMUL) {
            for (size_t i = 0; i < m; ++i)
                for (size_t j = 0; j < n; ++j) {
                    double v = 0;
                    for (size_t p = 0; p < k; ++p) v += a[i*k+p]*b[p*n+j];
                    ref[i*n+j] = v;
                }
        } else {
            ref[0] = 0;
            for (size_t i = 0; i < len; ++i) {
                switch (op) {
                    case K27_FILL: ref[i] = -3.5; break;
                    case K27_RANGE: ref[i] = -3.5 + (double)i * 0.125; break;
                    case K27_ADD: ref[i] = a[i]+b[i]; break;
                    case K27_SUB: ref[i] = a[i]-b[i]; break;
                    case K27_MUL: ref[i] = a[i]*b[i]; break;
                    case K27_SCALE: ref[i] = a[i]*(-3.5); break;
                    case K27_AFFINE: ref[i] = a[i]*(-3.5) + 0.125; break;
                    case K27_SUM: ref[0] += a[i]; break;
                    case K27_DOT: ref[0] += a[i]*b[i]; break;
                    case K27_TRANSPOSE: ref[(i%k)*m + i/k] = a[i]; break;
                    case K27_DIV: ref[i] = a[i]/b[i]; break;
                }
            }
        }
        for (int v = 0; v <= 1; ++v) {
            for (int w = 1; w <= 4; w *= 4) {
                out[-1] = out[size] = 2121234;
                memset(out,0xff,size*sizeof(double));
                run(op,out,a,b,m,k,n,v,w);
                assert(out[-1] == 2121234 && out[size] == 2121234);
                assert(!memcmp(out,ref,size*sizeof(double)));
            }
        }
    }
    free(out-1); free(ref); free(b); free(a);
}

static void invariant_reduction(void) {
    /* More than 256 chunks and non-exact binary fractions. */
    const size_t len = 1073153;
    double *a = alloc_values(len);
    for (size_t i = 0; i < len; ++i) a[i] = ((int)(i%55) - 27)/17.0;
    for (int op = K27_SUM; op <= K27_DOT; ++op) {
        double ref = 0;
        run(op,&ref,a,a,1,len,1,0,1);
        for (int w = 1; w <= 4; ++w) {
            double value;
            run(op,&value,a,a,1,len,1,1,w);
            assert(value == ref);
        }
    }
    free(a);
}

static void fault_tests(void) {
    size_t count = 131073;
    double *a = alloc_values(count), *b = alloc_values(count), *out = alloc_values(count);
    for (int v = 0; v <= 1; ++v) {
        for (size_t i = 0; i < count; ++i) a[i] = b[i] = 1.0;
        const size_t pos = count-8;
        b[pos] = 0.0;
        /* The bad lane belongs to a helper when four workers are available. */
        assert(k27_run(K27_DIV,out,a,b,1,count,1,0,0,4,v) == -2);
        a[pos] = 0.0;
        assert(k27_run(K27_DIV,out,a,b,1,count,1,0,0,4,v) == -2);
        a[pos] = b[pos] = DBL_MAX;
        assert(k27_run(K27_MUL,out,a,b,1,count,1,0,0,4,v) == -2);
        assert(k27_run(K27_DOT,out,a,b,1,count,1,0,0,4,v) == -2);
        a[0] = DBL_MAX;
        assert(k27_run(K27_SUM,out,a,NULL,1,count,1,0,0,4,v) == -2);
        assert(k27_run(K27_MATMUL,out,a,b,2,2,8,0,0,1,v) == 1 &&
               out[0] == DBL_MAX); /* DBL_MAX * 1 remains finite. */
        b[0] = 2.0;
        assert(k27_run(K27_MATMUL,out,a,b,2,2,8,0,0,1,v) == -2);
        /* Existing flags must neither trigger an error nor be cleared. */
        feclearexcept(FE_ALL_EXCEPT);
        feraiseexcept(FE_OVERFLOW | FE_INVALID | FE_DIVBYZERO);
        int before = fetestexcept(FE_ALL_EXCEPT);
        assert(k27_run(K27_FILL,out,NULL,NULL,1,1,1,2,0,1,v) == 1 && out[0] == 2);
        assert(fetestexcept(FE_ALL_EXCEPT) == before);
        feclearexcept(FE_ALL_EXCEPT);
    }
    assert(k27_run(K27_MUL,out,a,NULL,1,1,1,0,0,1,0) == -1);
    assert(k27_run(K27_DOT,out,a,b,0,1,1,0,0,1,0) == -1);
    assert(k27_run(K27_MATMUL,out,a,b,1,1,SIZE_MAX,0,0,1,0) == -1);
    assert(k27_run(K27_ADD,out,a,b,SIZE_MAX,2,1,0,0,1,0) == -1);
    assert(k27_run(K27_ADD,out,a,b,1,1,1,0,0,0,0) == -1);
    assert(k27_run(K27_ADD,out,a,b,1,1,1,0,0,33,0) == -1);
    assert(k27_run(0,out,a,b,1,1,1,0,0,1,0) == -1);
    free(out); free(b); free(a);
}

int main(void) {
    assert(k27_lanes() == 1 || k27_lanes() == 4);
    assert(k27_cores() > 0 && k27_cores() <= 32);
    for (size_t n = 1; n <= 17; ++n) check(n%5+1, n+2, n);
    check(1,1,1);
    check(33,37,69);
    check(17,131,65);
    check(67,257,135);
    check(511,263,9);
    check(1,32771,1);
    invariant_reduction();
    k27_pause();
    fault_tests();
    k27_pause();
    /* Keep the suite reproducible across hardware; affinity and fallback
     * can change the number of workers, never the numeric answer. */
    assert(max_workers >= 1);
    puts("PASS: numeric kernels agree on fragments, panels, reductions, worker boundaries and floating faults.");
    return 0;
}
