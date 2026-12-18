#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
static int touch(int *prev,int *next,int *used,int k,int cap,int insert) {
    if(!used[k]&&!insert)return 0;
    int d=k;
    if(!used[k]){
        if(used[0]<cap){used[0]++;d=0;}
        else {d=next[0];used[d]=0;}
    }
    if(d){next[prev[d]]=next[d];prev[next[d]]=prev[d];}
    used[k]=1;
    prev[k]=prev[0];next[prev[0]]=k;next[k]=0;prev[0]=k;
    return 1;
}
int main(int argc,char **argv) {
    int cap=atoi(argv[1]), n=atoi(argv[2]),m=cap*10;
    int *prev=calloc(m+1,sizeof(int)),*next=calloc(m+1,sizeof(int)),*used=calloc(m+1,sizeof(int));
    int64_t a=0,b=1;
    int hits=0;
    for(int i=0;i<n;i++){
        a=(1103515245*a+12345)%2147483648;
        b=(1103515245*b+12345)%2147483648;
        touch(prev,next,used,a%m+1,cap,1);
        hits+=touch(prev,next,used,b%m+1,cap,0);
    }
    printf("%d\n%d\n",hits,n-hits);
    free(prev);free(next);free(used);
}
