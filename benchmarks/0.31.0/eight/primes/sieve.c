#include <stdint.h>
#include <stdio.h>
#include <time.h>
#include <stdlib.h>
long now(){struct timespec ts;clock_gettime(CLOCK_MONOTONIC,&ts);return ts.tv_sec*1000+ts.tv_nsec/1000000;}
int64_t *sieve(long n){int64_t *a=calloc(n/2,sizeof(*a));for(long p=3;p*p<n;p+=2)if(!a[p/2])for(long j=p*p/2;j<n/2;j+=p)a[j]=1;return a;}
int main(){int64_t *a=NULL;long begin=now(),passes=0,elapsed=0;while(elapsed<5001){free(a);a=sieve(1000000);asm volatile(""::"r"(a):"memory");passes++;elapsed=now()-begin;}long count=1;for(long i=1;i<500000;i++)count+=1-a[i];printf("%ld\n%ld\n%ld\n",passes,elapsed,count);free(a);}
