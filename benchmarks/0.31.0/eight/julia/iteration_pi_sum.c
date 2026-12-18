// Independent benchmark entrypoint. Same loop order and checks as sibling Kun source.
#include <stdint.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#define q(a,b) ((a)/(b))
#define read() getchar()
#define println(x) printf("%.17g\n",(double)(x))
// Fold every pass into a checksum to make all 5 million terms observable.
int main(void) {
    long long i = 0;
    long long k = 0;
    long long n = 0;
    double total = 0.0;
    double value = 0.0;
    while (i < 500) {
        n = ((long long)read())*100;
        value = 0.0;
        k = 1;
        while (k <= n) {
            value = value + 1.0/((double)k*k);
            k = k+1;
        }
        total = total + value;
        i = i+1;
    }
    println(value);
    println(total);
}
