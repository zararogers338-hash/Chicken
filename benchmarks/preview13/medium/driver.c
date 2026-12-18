/* Timed C uses the upstream PolyBench/C kernel and initializer directly.
 * The harness replaces main, timing and printing. See LICENSE.txt. */
#include <inttypes.h>
#include <stdint.h>
#define main polybench_original_main
#if CASE==1
#include "official/atax.c"
static double A[M][N],x[N],y[N],tmp[M];
#define PREP() init_array(M,N,A,x)
#define CALL() kernel_atax(M,N,A,x,y,tmp)
#define CHECK() dump(y,N)
#define BATCH 4
#elif CASE==2
#include "official/bicg.c"
static double A[N][M],r[N],p[M],s[M],q[N];
#define PREP() init_array(M,N,A,r,p)
#define CALL() kernel_bicg(M,N,A,s,q,p,r)
#define CHECK() do {dump(s,M); dump(q,N);} while(0)
#define BATCH 4
#elif CASE==3
#include "official/gemm.c"
static double A[NI][NK],B[NK][NJ],C[NI][NJ],alpha,beta;
#define PREP() init_array(NI,NJ,NK,&alpha,&beta,C,A,B)
#define CALL() kernel_gemm(NI,NJ,NK,alpha,beta,C,A,B)
#define CHECK() dump(&C[0][0],NI*NJ)
#define BATCH 1
#elif CASE==4
#include "official/jacobi-2d.c"
static double A[N][N],B[N][N];
#define PREP() init_array(N,A,B)
#define CALL() kernel_jacobi_2d(TSTEPS,N,A,B)
#define CHECK() dump(&A[0][0],N*N)
#define BATCH 1
#endif
#undef main
static void dump(const double *v,size_t n) {
#ifdef ORACLE
    if(fwrite(v,sizeof(double),n,stdout)!=n) _exit(3);
#else
    uint64_t h=UINT64_C(1469598103934665603),g=UINT64_C(7809847782465536322);
    for(size_t j=0;j<n;j++){
        uint64_t u;
        memcpy(&u,v+j,sizeof u);
        h=h*UINT64_C(1099511628211)+u;
        g=g*UINT64_C(11400714819323198485)+u;
    }
    printf("%" PRIu64 "\n%" PRIu64 "\n",h,g);
    fflush(stdout);
#endif
}
int main(void) {
#ifdef ORACLE
    PREP();
    CALL();
    CHECK();
#else
    int cmd;
    while((cmd=getchar())!=EOF && cmd!=255) {
        PREP();
        puts("1");
        fflush(stdout);
        if(getchar()!=2) return 62;
        for(unsigned i=0;i<BATCH;i++){
            CALL();
            __asm__ volatile ("" : : : "memory");
        }
        puts("2");
        fflush(stdout);
        if(getchar()!=3) return 63;
        CHECK();
    }
#endif
    return 0;
}
