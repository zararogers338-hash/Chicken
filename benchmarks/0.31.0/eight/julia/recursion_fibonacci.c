// Independent benchmark entrypoint. Same loop order and checks as sibling Kun source.
#include <stdint.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#define q(a,b) ((a)/(b))
#define read() getchar()
#define println(x) printf("%.17g\n",(double)(x))
// Each input supplies the recursion depth to a fresh evaluation.
static long long fib(long long n) {
    if (n < 2) {
        return n;
    }
    return fib(n-1) + fib(n-2);
}
int main(void) {
    long long i = 0;
    long long total = 0;
    while (i < 1000) {
        total = total+fib(((long long)read()));
        i = i+1;
    }
    println(total);
}
