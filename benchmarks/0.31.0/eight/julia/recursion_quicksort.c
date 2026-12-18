// Independent benchmark entrypoint. Same loop order and checks as sibling Kun source.
#include <stdint.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#define q(a,b) ((a)/(b))
#define read() getchar()
#define println(x) printf("%.17g\n",(double)(x))
static void sortpart(double * data, long long lower, long long upper) {
    long long lo = lower;
    long long i = lo;
    long long j = upper;
    double pivot = 0.0;
    double swap = 0.0;
    while (i < upper) {
        pivot = data[q(lo+upper,2)];
        while (i <= j) {
            while (data[i] < pivot) {
                i = i+1;
            }
            while (data[j] > pivot) {
                j = j-1;
            }
            if (i <= j) {
                swap = data[i];
                data[i] = data[j];
                data[j] = swap;
                i = i+1;
                j = j-1;
            }
        }
        if (lo < j) {
            sortpart(data,lo,j);
        }
        lo = i;
        j = upper;
    }
}
int main(void) {
    long long seed = ((long long)read());
    long long t = 0;
    long long i = 0;
    double checksum = 0.0;
    double * data = calloc(5000,sizeof(double));
    long long bad = 0;
    while (t < 100) {
        i = 0;
        while (i < 5000) {
            seed = (1664525*seed+1013904223)%4294967296;
            data[i] = ((double)seed)/4294967296.0;
            i = i+1;
        }
        sortpart(data,0,4999);
        i = 0;
        while (i < 5000) {
            if (i > 0 && data[i] < data[i-1]) {
                bad = bad+1;
            }
            checksum = checksum+((double)i+1)*data[i];
            i = i+1;
        }
        t = t+1;
    }
    println(bad);
    println(checksum);
}
