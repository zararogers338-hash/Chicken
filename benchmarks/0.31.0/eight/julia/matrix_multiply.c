// Independent benchmark entrypoint. Same loop order and checks as sibling Kun source.
#include <stdint.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#define q(a,b) ((a)/(b))
#define read() getchar()
#define println(x) printf("%.17g\n",(double)(x))
// Dense matrices streamed in complete 250 by 250 panels.
// Each output is computed, consumed in a checksum and released.
static void fill(double * a, long long r, long long c, long long n, long long tile, long long matrix) {
    // One reproducible pseudorandom stream per panel; re-read it on reuse.
    long long seed = 11 + matrix*n*n + r*n + c;
    long long i = 0;
    while (i < tile*tile) {
        seed = (1664525*seed+1013904223)%4294967296;
        a[i] = ((double)seed)/4294967296.0;
        i = i+1;
    }
}
static void multiply(long long n, double * a, double * b, double * c) {
    long long i = 0;
    long long k = 0;
    long long j = 0;
    while (i < n) {
        k = 0;
        while (k < n) {
            j = 0;
            while (j < n) {
                c[i*n+j] = c[i*n+j] + a[i*n+k]*b[k*n+j];
                j = j+1;
            }
            k = k+1;
        }
        i = i+1;
    }
}

int main(void) {
    long long top = ((long long)read());
    long long n = top*256 + ((long long)read());
    long long tile = 250;
    double * a = calloc(tile*tile,sizeof(double));
    double * b = calloc(tile*tile,sizeof(double));
    double * c = calloc(tile*tile,sizeof(double));
    long long i = 0;
    long long j = 0;
    long long k = 0;
    long long p = 0;
    long long mid = q(n,2);
    double value = 0.0;
    double total = 0.0;
    while (i < n) {
        j = 0;
        while (j < n) {
            p = 0;
            while (p < tile*tile) {
                c[p] = 0.0;
                p = p+1;
            }
            k = 0;
            while (k < n) {
                fill(a,i,k,n,tile,0);
                fill(b,k,j,n,tile,1);
                multiply(tile,a,b,c);
                k = k+tile;
            }
            if (i <= mid && mid < i+tile && j <= mid && mid < j+tile) {
                value = c[(mid-i)*tile+mid-j];
            }
            p = 0;
            while (p < tile*tile) {
                total = total + c[p];
                p = p+1;
            }
            j = j+tile;
        }
        i = i+tile;
    }
    println(value);
    println(total);
}
