// Independent benchmark entrypoint. Same loop order and checks as sibling Kun source.
#include <stdint.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#define q(a,b) ((a)/(b))
#define read() getchar()
#define println(x) printf("%.17g\n",(double)(x))
// PLB2 bedcov. Range partitioning bounds the memory used by the implicit tree.
// Every intersecting interval is considered in each touched coordinate range.
static long long highxor(long long x, long long step, long long * tab) {
    long long y = q(x,step);
    long long a = tab[x%256+256*(y%256)];
    long long b = tab[q(x,256)%256+256*(q(y,256)%256)];
    long long c = tab[q(x,65536)%256+256*q(y,65536)];
    return q(x,16777216)*16777216 + c*65536 + b*256 + a;
}
static long long mix(long long x, long long * tab) {
    long long z = (highxor(x,65536,tab)*569420461)%4294967296;
    z = (highxor(z,32768,tab)*1935289751)%4294967296;
    return highxor(z,32768,tab);
}
// A record packs start and length as start*16384+length.
static void sortbypos(long long * data, long long lo, long long hi) {
    long long i = lo;
    long long j = hi;
    long long pivot = data[q(lo+hi,2)];
    long long swap = 0;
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
        sortbypos(data,lo,j);
    }
    if (i < hi) {
        sortbypos(data,i,hi);
    }
}
static long long buildtree(long long * data, long long * mx, long long lo, long long hi) {
    if (lo >= hi) {
        return 0;
    }
    long long mid = q(lo+hi,2);
    long long e = q(data[mid],16384)+data[mid]%16384;
    long long l = buildtree(data,mx,lo,mid);
    long long r = buildtree(data,mx,mid+1,hi);
    if (e < l) {
        e = l;
    }
    if (e < r) {
        e = r;
    }
    mx[mid] = e;
    return e;
}
// A sorted walk merges the returned hits without allocating a result vector.
static void visit(long long * data, long long * mx, long long lo, long long hi, long long a, long long b, long long * state) {
    long long mid = q(lo+hi,2);
    if (lo >= hi || mx[mid] <= a) {
        return;
    }
    long long start = q(data[mid],16384);
    long long stop = start+data[mid]%16384;
    if (lo < mid) {
        visit(data,mx,lo,mid,a,b,state);
    }
    if (start < b) {
        if (start < state[0]) {
            start = state[0];
        }
        if (stop > b) {
            stop = b;
        }
        if (start < stop) {
            state[0] = stop;
            state[1] = state[1]+stop-start;
        }
        if (mid+1 < hi) {
            visit(data,mx,mid+1,hi,a,b,state);
        }
    }
}
int main(void) {
    long long n = 0;
    long long i = 0;
    while (i < 4) {
        n = n*256+((long long)read());
        i = i+1;
    }
    long long * tab = calloc(65536,sizeof(long long));
    long long * data = calloc(200000,sizeof(long long));
    long long * mx = calloc(200000,sizeof(long long));
    long long * state = calloc(2,sizeof(long long));
    long long x = 0;
    long long y = 0;
    long long b = 0;
    long long lo = 0;
    long long hi = 0;
    long long part = 0;
    long long parts = 1;
    long long side = 0;
    long long s = 0;
    long long e = 0;
    long long size = 0;
    long long largest = 0;
    if (n > 195000) {
        parts = 6;
    }
    i = 0;
    while (i < 65536) {
        x = i%256;
        y = q(i,256);
        b = 1;
        while (b < 256) {
            if (q(x,b)%2 != q(y,b)%2) {
                tab[i] = tab[i]+b;
            }
            b = b*2;
        }
        i = i+1;
    }
    while (part < parts) {
        lo = q(268451840*part,parts);
        hi = q(268451840*(part+1),parts);
        x = 11;
        size = 0;
        side = 0;
        while (side < 2) {
            i = 0;
            while (i < n) {
                x = (x+2654435769)%4294967296;
                s = mix(x,tab)%268435456;
                x = (x+2654435769)%4294967296;
                if (s < hi && s+16384 > lo) {
                    e = s+mix(x,tab)%16384;
                    if (s < lo) {
                        s = lo;
                    }
                    if (e > hi) {
                        e = hi;
                    }
                    if (s < e) {
                        if (side==0) {
                            data[size] = s*16384+e-s;
                            size = size+1;
                        } else {
                            state[0] = s;
                            visit(data,mx,0,size,s,e,state);
                        }
                    }
                }
                i = i+1;
            }
            if (side==0 && size > 0) {
                sortbypos(data,0,size-1);
                largest = buildtree(data,mx,0,size);
            }
            side = side+1;
        }
        part = part+1;
    }
    println(state[1]);
}
