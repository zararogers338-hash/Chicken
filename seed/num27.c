/* Float64 array service. Only bounded packets and process-local identifiers
 * cross the VM boundary. A synchronous kernel never sees guest addresses. */
#define _POSIX_C_SOURCE 200809L
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include "handles.h"
#include "kernels27.h"

struct result { long value; unsigned long written; };
struct matrix { uint32_t id; size_t rows, cols; double *v; };
enum { SLOTS=256, MAX_WORDS=67108864, HEADER=32 };
static struct matrix live[SLOTS];
static unsigned sequence;
static size_t words;
static pid_t owner;
static int threads=1, vector=1, workers=1;
static char reason[192];

static struct result scalar(long x) { return (struct result){x,0}; }
static struct result fail(const char *why) {
    snprintf(reason,sizeof reason,"%s",why);
    return scalar(-1);
}
static struct result number(unsigned char *buf,double x) {
    if (!isfinite(x)) return fail("non-finite numerical result");
    memcpy(buf,&x,sizeof x);
    return (struct result){8,8};
}
static void release(struct matrix *a) {
    words-=a->rows*a->cols;
    free(a->v);
    *a=(struct matrix){0};
}
static void check_pid(void) {
    pid_t p=getpid();
    if (p!=owner) {
        for (size_t i=0;i<SLOTS;i++) if (live[i].id) release(live+i);
        owner=p; workers=1; reason[0]=0;
    }
}
static struct matrix *lookup(uint32_t id) {
    if (kun_id_has(id, KUN_MATRIX))
        for (size_t i=0;i<SLOTS;i++) if (live[i].id==id) return live+i;
    return NULL;
}
static struct matrix *reserve(size_t m,size_t n) {
    if (!m || !n || m>(MAX_WORDS-words)/n) {
        fail("expected positive dimensions within the 512 MiB array budget");
        return NULL;
    }
    size_t slot=0;
    while (slot<SLOTS && live[slot].id) ++slot;
    if (slot==SLOTS || !kun_id_available(sequence)) {
        fail("array handle limit reached"); return NULL;
    }
    void *memory=NULL;
    if (posix_memalign(&memory,64,m*n*sizeof(double))) {
        fail("array allocation failed"); return NULL;
    }
    words+=m*n;
    live[slot]=(struct matrix){kun_new_id(KUN_MATRIX, &sequence),m,n,memory};
    return live+slot;
}
static int finite_values(const double *v,size_t len) {
    for (size_t i=0;i<len;i++) if (!isfinite(v[i])) return 0;
    return 1;
}
/* Callers own their input both on success and failure. */
long kun_num_copy(const double *v,size_t m,size_t n) {
    check_pid(); reason[0]=0;
    if (!v) return fail("missing input").value;
    struct matrix *out=reserve(m,n);
    if (!out) return -1;
    if (!finite_values(v,m*n)) {
        release(out);return fail("non-finite input").value;
    }
    memcpy(out->v,v,m*n*sizeof(double));
    return out->id;
}

/* Solve A X = B by elimination with partial pivoting. Neither input changes.
 * The scratch matrix participates in the same quota as live results. */
static int solve(const struct matrix *a,const struct matrix *b,struct matrix *x) {
    size_t m=a->rows,n=b->cols;
    struct matrix *scratch=reserve(m,m);
    if (!scratch) return 0;
    double *u=scratch->v,*v=x->v;
    memcpy(u,a->v,m*m*sizeof(double));
    memcpy(v,b->v,m*n*sizeof(double));
    for (size_t j=0;j<m;j++) {
        size_t p=j;
        for (size_t i=j+1;i<m;i++) if (fabs(u[i*m+j])>fabs(u[p*m+j])) p=i;
        if (!isfinite(u[p*m+j]) || u[p*m+j]==0) {
            release(scratch); fail("singular matrix or non-finite pivot"); return 0;
        }
        if (p!=j) {
            for (size_t l=j;l<m;l++) {
                double t=u[j*m+l]; u[j*m+l]=u[p*m+l]; u[p*m+l]=t;
            }
            for (size_t l=0;l<n;l++) {
                double t=v[j*n+l]; v[j*n+l]=v[p*n+l]; v[p*n+l]=t;
            }
        }
        for (size_t i=j+1;i<m;i++) {
            double ratio=u[i*m+j]/u[j*m+j];
            for (size_t l=j+1;l<m;l++) u[i*m+l]-=ratio*u[j*m+l];
            for (size_t l=0;l<n;l++) v[i*n+l]-=ratio*v[j*n+l];
        }
    }
    for (size_t j=m;j--;) {
        for (size_t l=j+1;l<m;l++)
            for (size_t k=0;k<n;k++) v[j*n+k]-=u[j*m+l]*v[l*n+k];
        for (size_t k=0;k<n;k++) v[j*n+k]/=u[j*m+j];
    }
    release(scratch);
    if (!finite_values(v,m*n)) { fail("non-finite solution");return 0; }
    return 1;
}
static struct result operation(unsigned op,struct matrix *a,struct matrix *b,
                               const uint32_t *arg,double x,double y,unsigned char *buf) {
    size_t m=a?a->rows:arg[2],k=a?a->cols:arg[3],n=b?b->cols:1;
    size_t r=m,c=k;
    if (b) {
        if (op==11) {
            if (k!=b->rows) return fail("matmul requires A.cols == B.rows");
            c=n;
        } else if (op==25) {
            if (m!=b->rows) return fail("hstack requires equal row counts");
            c=k+n;
        } else if (op==26) {
            if (m!=k || m!=b->rows) return fail("solve requires square A and matching B.rows");
            c=n;
        } else if (m!=b->rows || k!=b->cols) return fail("expected arrays of the same shape");
    }
    if (op==10) { r=k;c=m; }
    if (op==20) {
        r=arg[2]; c=arg[3];
        if (!r || !c || r>MAX_WORDS/c || r*c!=m*k) return fail("reshape must preserve element count");
    }
    if (op==23 || op==24) {
        double v=a->v[0];
        for (size_t i=1;i<m*k;i++)
            if (op==23 ? a->v[i]<v : a->v[i]>v) v=a->v[i];
        workers=1; return number(buf,v);
    }
    if (op==8 || op==9 || op==22) {
        double v=0;
        int used=k27_run(op==22?8:(int)op,&v,a->v,b?b->v:NULL,m,k,n,x,y,threads,vector);
        if (used<1) return fail("non-finite reduction or worker failure");
        workers=used; return number(buf,op==22?v/(double)(m*k):v);
    }
    struct matrix *out=reserve(r,c);
    if (!out) return scalar(-1);
    workers=1;
    if (op==13) {
        memset(out->v,0,r*c*sizeof(double));
        for (size_t i=0;i<r && i<c;i++) out->v[i*c+i]=1;
    } else if (op==20 || op==21) {
        memcpy(out->v,a->v,r*c*sizeof(double));
    } else if (op==25) {
        for (size_t i=0;i<r;i++) {
            memcpy(out->v+i*c,a->v+i*k,k*sizeof(double));
            memcpy(out->v+i*c+k,b->v+i*n,n*sizeof(double));
        }
    } else if (op==26) {
        if (!solve(a,b,out)) {release(out);return scalar(-1);}
    } else {
        int used=k27_run((int)op,out->v,a?a->v:NULL,b?b->v:NULL,m,k,n,x,y,threads,vector);
        if (used<1) {
            release(out);
            return fail(used==-2?"floating overflow, invalid operation or division by zero":"kernel failed");
        }
        workers=used;
    }
    return scalar(out->id);
}

/* Packet layout: u32 handle A, B, row, column, then doubles x, y. For
 * transfer operations row is a zero-based flat offset. Only successful
 * reads write the declared prefix back to the guest. */
struct result kun_num(unsigned service,unsigned op,unsigned char *buf,unsigned long cap) {
    check_pid();
    if (!buf || service!=93 || cap>65536) return fail("invalid numerical request");
    if (!op) {
        size_t n=strlen(reason);
        if (n>cap) n=cap;
        memcpy(buf,reason,n); return (struct result){(long)n,n};
    }
    reason[0]=0;
    if (cap<HEADER) return fail("incomplete numerical packet");
    uint32_t arg[4];
    double x,y;
    memcpy(arg,buf,16); memcpy(&x,buf+16,8); memcpy(&y,buf+24,8);
    if (!isfinite(x) || !isfinite(y)) return fail("non-finite argument");
    switch (op) {
        case 30:
            if (arg[0]>1) return fail("invalid SIMD flag");
            vector=(int)arg[0];
            return scalar(vector?k27_lanes():1);
        case 31:return scalar(vector?k27_lanes():1);
        case 32:
            if (arg[0]<1 || arg[0]>32) return fail("threads must be in 1..32");
            {
                int bound=k27_cores();
                int next=(int)arg[0]<bound?(int)arg[0]:bound;
                if (threads>next) k27_pause();
                threads=next;
            }
            return scalar(threads);
        case 33:return scalar(k27_cores());
        case 34:return scalar(workers);
        case 35:return scalar((long)words*8);
        case 36:return fail("float array length must equal rows * cols and match the transfer size");
    }
    if (op==1 || op==2 || op==13)
        return operation(op,NULL,NULL,arg,x,y,buf);
    struct matrix *a=lookup(arg[0]),*b=NULL;
    if (!a) return fail("invalid or closed numerical array");
    size_t row=arg[2],col=arg[3],size=a->rows*a->cols;
    switch (op) {
        case 3:case 4:case 5:case 9:case 11:case 12:case 25:case 26:
            b=lookup(arg[1]);
            if (!b) return fail("invalid or closed second array");
            break;
        case 6:case 7:case 8:case 10:case 20:case 21:case 22:case 23:case 24:break;
        case 14:case 15:
            if (row>=a->rows || col>=a->cols) return fail("index outside array");
            if (op==14) return number(buf,a->v[row*a->cols+col]);
            a->v[row*a->cols+col]=x; return scalar(0);
        case 16:return scalar((long)a->rows);
        case 17:return scalar((long)a->cols);
        case 18:release(a); return scalar(0);
        case 19:return scalar((long)size);
        case 27:case 28: {
            if (row>=size || col>size-row || !col || col*8!=cap-HEADER)
                return fail("invalid transfer window");
            if (op==28) {
                memcpy(buf,a->v+row,col*8);
                return (struct result){(long)col*8,col*8};
            }
            for (size_t i=0;i<col;i++) {
                double v; memcpy(&v,buf+HEADER+i*8,8);
                if (!isfinite(v)) return fail("non-finite array element");
            }
            memcpy(a->v+row,buf+HEADER,col*8);
            return scalar(0);
        }
        default:return fail("unknown numerical operation");
    }
    return operation(op,a,b,arg,x,y,buf);
}
