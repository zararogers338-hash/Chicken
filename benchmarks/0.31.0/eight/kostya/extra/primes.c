// Independent benchmark entrypoint. Same loop order and checks as sibling Kun source.
#include <stdint.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#define q(a,b) ((a)/(b))
#define read() getchar()
#define println(x) printf("%.17g\n",(double)(x))
// Atkin toggles stored in 32-bit words. Every decimal prefix has a two-bit
// trie slot: 0 absent, 1 branch, 2 terminal. Child d of p lives at 10*p+d.
static void toggle(long long * words, long long * powers, long long k) {
    long long p = q(k,32);
    long long m = powers[k%32];
    if (q(words[p],m)%2==0) {
        words[p] = words[p]+m;
    } else {
        words[p] = words[p]-m;
    }
}
static long long marked(long long * words, long long * powers, long long k) {
    return q(words[q(k,32)],powers[k%32])%2;
}
static void sieve(long long n, long long * words, long long * powers) {
    if (n >= 2) {
        toggle(words,powers,2);
    }
    if (n >= 3) {
        toggle(words,powers,3);
    }
    long long x = 1;
    long long y = 0;
    long long k = 0;
    while (x*x < n) {
        y = 1;
        while (y*y < n) {
            k = 4*x*x+y*y;
            if (k <= n && (k%12==1 || k%12==5)) {
                toggle(words,powers,k);
            }
            k = 3*x*x+y*y;
            if (k <= n && k%12==7) {
                toggle(words,powers,k);
            }
            k = 3*x*x-y*y;
            if (x > y && k <= n && k%12==11) {
                toggle(words,powers,k);
            }
            y = y+1;
        }
        x = x+1;
    }
    x = 5;
    while (x*x <= n) {
        if (marked(words,powers,x)!=0) {
            k = x*x;
            while (k <= n) {
                if (marked(words,powers,k)!=0) {
                    toggle(words,powers,k);
                }
                k = k+x*x;
            }
        }
        x = x+1;
    }
}
static long long node(long long * trie, long long * powers, long long key) {
    return q(trie[q(key,16)],powers[(key%16)*2])%4;
}
static void insertkey(long long * trie, long long * powers, long long key) {
    long long p = key;
    long long status = 2;
    long long ix = 0;
    while (p > 0) {
        if (node(trie,powers,p)!=0) {
            return;
        }
        ix = q(p,16);
        trie[ix] = trie[ix]+status*powers[2*(p%16)];
        p = q(p,10);
        status = 1;
    }
}
static void solve(long long n, long long prefix) {
    long long * mask = calloc(32,sizeof(long long));
    mask[0] = 1;
    long long i = 1;
    while (i < 32) {
        mask[i] = mask[i-1]*2;
        i = i+1;
    }
    long long * flags = calloc(q(n,32)+1,sizeof(long long));
    long long * trie = calloc(q(n,16)+1,sizeof(long long));
    sieve(n,flags,mask);
    long long count = 0;
    i = 2;
    while (i <= n) {
        if (marked(flags,mask,i)!=0) {
            insertkey(trie,mask,i);
            count = count+1;
        }
        i = i+1;
    }
    println(count);
    long long div = 1;
    while (div*10 <= prefix) {
        div = div*10;
    }
    long long p = 0;
    while (div > 0) {
        p = p*10+q(prefix,div)%10;
        if (p > n || node(trie,mask,p)==0) {
            return;
        }
        div = q(div,10);
    }
    // Both benchmark subtrees have fewer than 256 nodes. Ascending digits
    // within each level give increasing numeric order without a second sort.
    long long * pending = calloc(256,sizeof(long long));
    long long first = 0;
    long long last = 1;
    long long d = 0;
    long long child = 0;
    pending[0] = p;
    while (first < last) {
        p = pending[first];
        first = first+1;
        if (node(trie,mask,p)==2) {
            println(p);
        }
        d = 0;
        while (d < 10) {
            child = p*10+d;
            if (child <= n && node(trie,mask,child)!=0) {
                if (last >= 256) {
                    println(-1);
                    return;
                }
                pending[last] = child;
                last = last+1;
            }
            d = d+1;
        }
    }
}
int main(void) {
    solve(100,2);
    solve(5000000,32338);
}
