#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
int main(void) {
    unsigned n = getchar();
    unsigned long long total = 0;
    char buffer[16];
    for (int i=0; i<100000; ++i) {
        n = n*1664525u+1013904223u;
        snprintf(buffer,sizeof buffer,"%x",n);
        unsigned long decoded = strtoul(buffer,0,16);
        if (decoded!=n) return 1;
        total+=decoded;
    }
    printf("%llu\n",total);
}
