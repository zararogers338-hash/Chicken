/* Three further independent C ports. Input and batch protocol match driver.c. */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <limits.h>
#include <ctype.h>

static inline void expose(void *p) {
    __asm__ volatile("" : : "r"(p) : "memory");
}
static void *allocate(size_t n, size_t element) {
    void *p = calloc(n, element);
    if (!p) abort();
    return p;
}
#include "rap.h"
#include "havlak.h"
#include "deltablue.h"

int main(int argc, char **argv) {
    int (*volatile run)(int) = NULL;
    if (argc != 2) return 1;
    if (!strcmp(argv[1], "Json")) {
        load_rap();
        run = json_bench;
    } else if (!strcmp(argv[1], "DeltaBlue")) {
        run = delta_bench;
    } else if (!strcmp(argv[1], "Havlak")) {
        run = havlak;
    } else return 1;
    for (;;) {
        int reps = getchar();
        if (reps <= 0) break;
        int hi = getchar(), lo = getchar();
        if (hi < 0 || lo < 0) return 2;
        int size = hi * 256 + lo;
        int64_t total = 0;
        for (int i = 0; i < reps; i++) total += run(size);
        printf("%lld\n", (long long)total);
        fflush(stdout);
    }
    free(rap);
    return 0;
}
