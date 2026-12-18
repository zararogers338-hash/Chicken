#include "kernels.c"
#include "macro.c"

typedef int (*bench)(int);
typedef struct { const char *name; bench run; } item;
static const item tests[]={
    {"Bounce",bounce},{"List",list},{"Permute",permute},{"Queens",queens},
    {"Sieve",sieve},{"Storage",storage},{"Towers",towers},{"NBody",nbody},
    {"Mandelbrot",mandelbrot},{"Richards",richards},{"CD",cd}
};
int main(int argc,char **argv) {
    if(argc!=2)return 1;
    bench volatile test=NULL;
    for(size_t i=0;i<sizeof tests/sizeof *tests;i++)
        if(!strcmp(argv[1],tests[i].name))test=tests[i].run;
    if(!test)return 1;
    for(;;){
        int reps=getchar();
        if(reps<=0)break;
        int hi=getchar(),lo=getchar(),n=hi*256+lo;
        int64_t total=0;
        for(int i=0;i<reps;i++)total+=test(n);
        printf("%lld\n",(long long)total);
        fflush(stdout);
    }
    return 0;
}
