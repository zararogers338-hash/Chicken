#ifndef KUN_KERNELS27_H
#define KUN_KERNELS27_H

#include <stddef.h>

enum k27_operation {
    K27_FILL = 1, K27_RANGE, K27_ADD, K27_SUB, K27_MUL, K27_SCALE,
    K27_AFFINE, K27_SUM, K27_DOT, K27_TRANSPOSE, K27_MATMUL, K27_DIV
};

int k27_lanes(void);
int k27_cores(void);
void k27_pause(void);

/* Contiguous row-major doubles. The caller owns and validates the full
 * buffers. A and B may coincide, but output must be separate. A is m x k.
 * Only matmul uses n (B is k x n). Reductions write one double.
 * Returns the number of workers actually used, including the caller. */
int k27_run(int op, double *out, const double *a, const double *b,
            size_t m, size_t k, size_t n, double x, double y,
            int threads, int vector);

#endif
