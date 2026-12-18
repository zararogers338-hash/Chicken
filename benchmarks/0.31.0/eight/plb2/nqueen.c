#include <stdio.h>
#include <stdlib.h>
// Iterative bit masks, aligned to the same PLB2 search as the other two ports.
static int solve(int n) {
    int left[16]={0}, center[16]={0}, right[16]={0}, next[16]={0};
    int row=0, total=0, mask=(1<<n)-1;
    while (row>=0) {
        int free=mask & ~(left[row]|center[row]|right[row]);
        int col=next[row];
        if (!(free>>col)) { next[row--]=0; continue; }
        if (row==n-1) { ++total; --row; continue; }
        while (!(free&(1<<col))) ++col;
        int bit=1<<col;
        next[row]=col+1;
        left[row+1]=((left[row]|bit)<<1)&mask;
        center[row+1]=center[row]|bit;
        right[row+1]=(right[row]|bit)>>1;
        ++row;
    }
    return total;
}
int main(int argc,char **argv) {
    int n=atoi(argv[1]);
    if(n<1 || n>15) return 1;
    printf("%d\n",solve(n));
}
