#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
void sieve(int n) {
    int flags[65536],primes[10000],count=0,np=0;
    for(int base=0;base<n;base+=65536) {
        int width=n-base<65536?n-base:65536;
        memset(flags,0,sizeof flags);
        for(int q=0;q<np;q++){
            int p=primes[q];
            for(int j=(p-base%p)%p;j<width;j+=p) flags[j]=1;
        }
        for(int i=base?0:2;i<width;i++) if(!flags[i]) {
            count++;
            if(!base&&(int64_t)i*i<n) {
                primes[np++]=i;
                for(int j=i*i;j<width;j+=i)flags[j]=1;
            }
        }
    }
    printf("%d %d\n",n,count);
}
int main(int argc,char **argv){
    int n=10000<<atoi(argv[1]);
    for(int i=0;i<3;i++,n/=2)sieve(n);
}
