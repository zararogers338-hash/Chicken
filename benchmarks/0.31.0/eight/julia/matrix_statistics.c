// Independent benchmark entrypoint. Same loop order and checks as sibling Kun source.
#include <stdint.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#define q(a,b) ((a)/(b))
#define read() getchar()
#define println(x) printf("%.17g\n",(double)(x))
// Block matrices P=[A B C D] and Q=[A B; C D], each block 5 by 5.
// The input is filled with independent draws from the polar normal sampler.
static long long normal(double * data, long long seed) {
    long long i = 0;
    double x = 0.0;
    double y = 0.0;
    double r = 0.0;
    long long s = seed;
    while (i < 100) {
        s = (1664525*s+1013904223)%4294967296;
        x = ((double)s)/2147483648.0-1.0;
        s = (1664525*s+1013904223)%4294967296;
        y = ((double)s)/2147483648.0-1.0;
        r = x*x + y*y;
        if (r < 1.0 && r > 0.0) {
            data[i] = x*sqrt((0.0-2.0*log(r))/r);
            i = i+1;
        }
    }
    return s;
}
static void product(double * a, double * b, double * c, long long n, long long kmax) {
    long long i = 0;
    long long j = 0;
    long long k = 0;
    while (i < n) {
        j = 0;
        while (j < n) {
            c[i*n+j] = 0.0;
            k = 0;
            while (k < kmax) {
                c[i*n+j] = c[i*n+j] + a[i*kmax+k]*b[k*n+j];
                k = k+1;
            }
            j = j+1;
        }
        i = i+1;
    }
}
static double moment(double * x, double * tr, double * first, double * second, long long m, long long n) {
    long long i = 0;
    long long j = 0;
    double result = 0.0;
    while (i < m) {
        j = 0;
        while (j < n) {
            tr[j*m+i] = x[i*n+j];
            j = j+1;
        }
        i = i+1;
    }
    product(tr,x,first,n,m);
    product(first,first,second,n,n);
    product(second,second,first,n,n);
    i = 0;
    while (i < n) {
        result = result+first[i*n+i];
        i = i+1;
    }
    return result;
}
static double ratio(double * a) {
    double sum = 0.0;
    double square = 0.0;
    long long i = 0;
    while (i < 1000) {
        sum = sum+a[i];
        square = square+a[i]*a[i];
        i = i+1;
    }
    return sqrt(1000.0*(1000.0*square-sum*sum)/(999.0*sum*sum));
}
int main(void) {
    long long seed = ((long long)read());
    double * data = calloc(100,sizeof(double));
    double * wide = calloc(100,sizeof(double));
    double * square = calloc(100,sizeof(double));
    double * tr = calloc(100,sizeof(double));
    double * first = calloc(400,sizeof(double));
    double * second = calloc(400,sizeof(double));
    double * u = calloc(1000,sizeof(double));
    double * v = calloc(1000,sizeof(double));
    long long t = 0;
    long long i = 0;
    long long block = 0;
    long long r = 0;
    long long c = 0;
    while (t < 1000) {
        seed = normal(data,seed);
        i = 0;
        while (i < 100) {
            block = q(i,25);
            r = q(i,5)%5;
            c = i%5;
            wide[20*r+5*block+c] = data[i];
            square[10*(5*q(block,2)+r)+5*(block%2)+c] = data[i];
            i = i+1;
        }
        u[t] = moment(wide,tr,first,second,5,20);
        v[t] = moment(square,tr,first,second,10,10);
        t = t+1;
    }
    println(ratio(u));
    println(ratio(v));
}
