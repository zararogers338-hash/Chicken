#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
typedef int64_t word;
static void build(word *a,int i,int size){
    if(i<size){a[i]=0;build(a,i*2,size);build(a,i*2+1,size);}
}
static word* create(int size){
    word* a=calloc(size,sizeof(*a));
    build(a,1,size);
    return a;
}
static word digest(word *a,int i,int size){
    if(i>=size)return 1;
    word l=digest(a,i*2,size),r=digest(a,i*2+1,size);
    a[i]=l*1048576+r;
    if(i==1)a[0]=l+r;
    return l+r;
}
static int check(word *a,int i,int size,word expected){
    if(i>=size)return expected==1;
    word l=a[i]/1048576,r=a[i]%1048576;
    return l+r==expected && check(a,i*2,size,l) && check(a,i*2+1,size,r);
}
static void show(word *a,int size){
    printf("%ld\n",digest(a,1,size));
    puts(check(a,1,size,a[0])?"true":"false");
    free(a);
}
int main(int argc,char **argv){
    int d=atoi(argv[1]),size=1<<d;
    show(create(size*2),size*2);
    word *tree=create(size);
    for(int level=4;level<=d;level+=2){
        int n=1<<(d-level+4);
        word sum=0;
        for(int j=0;j<n;j++){
            word *a=create(1<<level);
            sum+=digest(a,1,1<<level);
            free(a);
        }
        printf("%d %ld\n",n,sum);
    }
    show(tree,size);
}
