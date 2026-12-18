// Independent benchmark entrypoint. Same loop order and checks as sibling Kun source.
#include <stdint.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#define q(a,b) ((a)/(b))
#define read() getchar()
#define println(x) printf("%.17g\n",(double)(x))
static long long mand(double x, double y, long long cap) {
    double re = x;
    double im = y;
    long long steps = 0;
    double tmp = 0.0;
    while (steps < cap) {
        if (re*re+im*im > 4.0) {
            return steps;
        }
        tmp = re*re-im*im+x;
        im = re*im+im*re+y;
        re = tmp;
        steps = steps+1;
    }
    return steps;
}
int main(void) {
    long long t = 0;
    long long cap = 0;
    long long total = 0;
    long long x = 0;
    long long y = 0;
    long long * a = calloc(546,sizeof(long long));
    while (t < 1000) {
        cap = ((long long)read());
        x = 0;
        while (x < 26) {
            y = 0;
            while (y < 21) {
                a[x*21+y] = mand(-2.0+((double)x)*0.1,-1.0+((double)y)*0.1,cap);
                y = y+1;
            }
            x = x+1;
        }
        x = 0;
        while (x < 546) {
            total = total+a[x];
            x = x+1;
        }
        t = t+1;
    }
    println(total);
}
