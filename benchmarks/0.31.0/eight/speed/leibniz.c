#include <stdio.h>
#include <stdint.h>
int main(void){double sign=1,s=0;for(int i=0;i<@N@;i++){s+=sign/(i*2+1);sign=-sign;}union {double x;uint64_t y;}q={4*s};printf("%.17g\n%lu\n",q.x,q.y);}
