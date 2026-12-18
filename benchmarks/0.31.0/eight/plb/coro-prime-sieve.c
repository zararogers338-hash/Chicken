#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
// Explicit resumable stages, single-slot mailboxes and round-robin scheduling.
struct stage {uint16_t p[128];int used;};
int resume(struct stage *s,int *in,int *out,int goal){
    int x=*in;
    if(!x||*out)return 0;
    *in=0;
    for(int i=0;i<s->used;i++)if(x%s->p[i]==0)return 0;
    if(s->used==128)*out=x;
    else {
        s->p[s->used++]=x;
        printf("%d\n",x);
        if(s->used==goal)return 1;
    }
    return 0;
}
int main(int argc,char **argv){
    int n=atoi(argv[1]),count=(n+127)/128;
    int *slots=calloc(count+1,sizeof(*slots));
    struct stage *pipeline=calloc(count,sizeof(*pipeline));
    int x=2,done=0;
    while(!done){
        if(!slots[0])slots[0]=x++;
        for(int i=0;i<count;i++)done|=resume(&pipeline[i],slots+i,slots+i+1,n-i*128);
    }
    free(slots);free(pipeline);
}
