/* Bounded descriptors only. Verify rejected input and an OS publication failure. */
#define _GNU_SOURCE
#include <sys/mman.h>
#include <assert.h>
#include <errno.h>
static int reject_rx(void *p,size_t len,int prot) {
    (void)p; (void)len;
    assert(prot==(PROT_READ|PROT_EXEC));
    errno=EACCES;
    return -1;
}
#define mprotect reject_rx
#include "../seed/tier2917.c"
int main(void) {
    struct arm a={0};
    assert(!compile(&a,1));
    a.size=OPS+1;
    assert(!compile(&a,1));
    a.size=1;
    a.code[0]=(struct op){3,63};
    assert(!compile(&a,1));
    a.code[0]=(struct op){2,2};
    assert(!compile(&a,2));
    a.code[0]=(struct op){1,10};
    a.code[1]=(struct op){1,20};
    a.code[2]=(struct op){999,0};
    a.size=3;
    assert(!compile(&a,1));
    a.code[2]=(struct op){62,0};
    assert(!compile(&a,1) && errno==EACCES && !pages);
    struct site *site=kun2917_sites;
    struct plan *p=calloc(1,sizeof(*p)+sizeof(a));
    assert(p);p->n=1;p->nargs=1;p->flags=2;p->hot=16;p->arms[0]=a;
    kun2917_observe(site,p,1,42);
    assert(site->count==1 && site->key[0]==1);
    uintptr_t fallback=site->entry[0];
    site->hits[0]=32;
    kun2917_observe(site,p,1,42);
    assert(site->entry[0]==fallback && !site->kernel[0] && !pages);
    free(p);return 0;
}
