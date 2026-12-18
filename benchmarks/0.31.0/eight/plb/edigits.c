#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
int main(int argc,char **argv){
    int n=atoi(argv[1]),size=(n+7)/8+8;
    int64_t *a=calloc(size,sizeof(*a));
    a[0]=1;
    for(int64_t k=n/3+200;k>0;k--){
        int64_t r=0;
        for(int j=0;j<size;j++){
            int64_t x=r*100000000+a[j];
            a[j]=x/k;
            r=x%k;
        }
        a[0]++;
    }
    printf("%ld",a[0]);
    for(int i=1,p=10000000;i<n;i++){
        putchar('0'+a[1+(i-1)/8]/p%10);
        p/=10;
        if(!p)p=10000000;
    }
    putchar('\n');
    free(a);
}
