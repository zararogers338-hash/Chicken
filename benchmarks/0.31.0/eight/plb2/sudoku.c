// Independent benchmark entrypoint. Same loop order and checks as sibling Kun source.
#include <stdint.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#define q(a,b) ((a)/(b))
#define read() getchar()
#define println(x) printf("%.17g\n",(double)(x))
// Exact cover by maintaining column capacities and row conflict counts.
// Update all four consumed constraints, then revisit affected rows.
static void change(long long id, long long delta, long long * cols, long long * rows, long long * available, long long * blocked) {
    long long p = id*4;
    long long col = 0;
    long long r = 0;
    long long other = 0;
    long long j = 0;
    long long k = 0;
    while (p < id*4+4) {
        col = cols[p];
        available[col] = available[col]+1000*delta;
        j = col*9;
        while (j < col*9+9) {
            r = rows[j];
            blocked[r] = blocked[r]+delta;
            if ((delta==1 && blocked[r]==1) || (delta== -1 && blocked[r]==0)) {
                k = 4*r;
                while (k < 4*r+4) {
                    other = cols[k];
                    available[other] = available[other]-delta;
                    k = k+1;
                }
            }
            j = j+1;
        }
        p = p+1;
    }
}
static long long search(long long left, long long * cols, long long * rows, long long * available, long long * blocked, long long * grid) {
    long long c = 0;
    long long best = 10;
    long long selected = 0;
    long long answer = 0;
    long long id = 0;
    long long j = 0;
    if (left==0) {
        while (j < 81) {
            answer = (answer*31+grid[j])%1000000007;
            j = j+1;
        }
        return answer;
    }
    while (c < 324 && best > 1) {
        if (available[c] < best) {
            selected = c;
            best = available[c];
        }
        c = c+1;
    }
    if (best==0) {
        return 0;
    }
    j = selected*9;
    while (j < selected*9+9) {
        id = rows[j];
        if (blocked[id]==0) {
            grid[q(id,9)] = id%9+1;
            change(id,1,cols,rows,available,blocked);
            answer = answer + search(left-1,cols,rows,available,blocked,grid);
            change(id,-1,cols,rows,available,blocked);
        }
        j = j+1;
    }
    return answer;
}
int main(void) {
    long long rounds = ((long long)read());
    long long * puzzles = calloc(1620,sizeof(long long));
    long long * grid = calloc(81,sizeof(long long));
    long long * cols = calloc(2916,sizeof(long long));
    long long * rows = calloc(2916,sizeof(long long));
    long long * available = calloc(324,sizeof(long long));
    long long * blocked = calloc(729,sizeof(long long));
    long long p = 0;
    long long r = 0;
    long long c = 0;
    long long num = 0;
    long long t = 0;
    long long x = 0;
    long long left = 0;
    long long h = 0;
    long long one = 0;
    while (p < 1620) {
        puzzles[p] = ((long long)read());
        p = p+1;
    }
    p = 0;
    while (p < 729) {
        r = q(p,81);
        c = q(p,9)%9;
        num = p%9;
        cols[4*p] = q(p,9);
        cols[4*p+1] = 81+27*q(r,3)+9*q(c,3)+num;
        cols[4*p+2] = 162+9*r+num;
        cols[4*p+3] = 243+9*c+num;
        p = p+1;
    }
    p = 0;
    while (p < 2916) {
        c = cols[p];
        rows[c*9+available[c]] = q(p,4);
        available[c] = available[c]+1;
        p = p+1;
    }
    while (t < rounds*20) {
        p = 0;
        while (p < 729) {
            blocked[p] = 0;
            p = p+1;
        }
        p = 0;
        while (p < 324) {
            available[p] = 9;
            p = p+1;
        }
        p = 0;
        left = 81;
        while (p < 81) {
            x = puzzles[(t%20)*81+p];
            grid[p] = x;
            if (x > 0) {
                change(p*9+x-1,1,cols,rows,available,blocked);
                left = left-1;
            }
            p = p+1;
        }
        one = search(left,cols,rows,available,blocked,grid);
        if (t < 20) {
            println(one);
        }
        h = (h*31+one)%1000000007;
        t = t+1;
    }
    println(h);
}
