#include <stdio.h>
int main(void){
    for(int i=1;i<=100000;++i) printf("%d %d\n",i,i+1);
    return ferror(stdout)!=0;
}
