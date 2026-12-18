/* P17. Only the compiler's small, typed expression language reaches the
 * register emitter. No guest word is a code pointer, immediate or offset.
 * Slots belong to one executable / single foreground Kun thread. A fork
 * inherits the same read-only code by COW. Unrooted guest indices are valid only for the matching GC epoch. */
#define _GNU_SOURCE
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include <errno.h>

__attribute__((used)) static const char feature[]="KUN2918_IC_V2";
enum { SITE_LIMIT=256, ARM_LIMIT=24, WIDTH=4, OPS=48, MAX_PAGES=256 };
struct site {
    uint32_t count,misses,mask,pc;
    uint32_t key[WIDTH];
    uint64_t hits[WIDTH];
    uintptr_t entry[WIDTH];
    uintptr_t kernel[WIDTH];
    struct { uint64_t receiver,payload,epoch; uintptr_t fn; } memo[WIDTH];
};
_Static_assert(sizeof(struct site)==256 && offsetof(struct site,memo)==128 && offsetof(struct site,key)==16 &&
    offsetof(struct site,hits)==32 && offsetof(struct site,entry)==64 &&
    offsetof(struct site,kernel)==96,"inline-cache layout");
_Alignas(64) struct site kun2917_sites[SITE_LIMIT];
static unsigned pages;
struct op { uint32_t kind, value; };
struct arm { int32_t offset; uint32_t size; struct op code[OPS]; };
struct plan { uint32_t nargs,n; int32_t hot; uint32_t flags; struct arm arms[]; };
struct buffer { unsigned char code[4096]; unsigned n,fix[4*OPS+1],branches; };
static void b(struct buffer *w,unsigned byte){w->code[w->n++]=(unsigned char)byte;}
static void word(struct buffer *w,uint32_t u){memcpy(w->code+w->n,&u,4);w->n+=4;}
static void branch(struct buffer *w,unsigned cond) {
    b(w,15); b(w,cond); w->fix[w->branches++]=w->n;word(w,0);
}
#include "tier2918.inc"
/* A register-stack compiler. RBX+8*R13 ends the checked argument vector, RSI the
 * first field of the current payload record. Return {value,ok} in RAX,RDX.
 * The three volatile registers RAX,RCX,RDX hold the live values. No spills,
 * external symbols, guest stores, stack operations or arbitrary branches. */
static uintptr_t compile(const struct arm *a,unsigned nargs) {
    if(!a->size||a->size>OPS||!nargs||nargs>10||pages>=MAX_PAGES)return 0;
    struct buffer w={0};
    unsigned live=0,need=0;
    int wide=0,depth=0;
    for(unsigned i=0;i<a->size;i++){
        unsigned k=a->code[i].kind;
        if(k<=3){if(++depth>3)wide=1;}
        else if(k!=21&&k!=22&&k!=23&&k!=61&&k!=62&&k!=63&&k!=64)wide=1;
        else --depth;
    }
    for(unsigned i=0;i<a->size;i++){
        struct op x=a->code[i];
        if(x.kind==3){
            if(x.value>=63)return 0;
            if(x.value>=need)need=x.value+1;
        }
    }
    b(&w,0xf3);b(&w,0x0f);b(&w,0x1e);b(&w,0xfa); /* endbr64 */
    /* Establish the watermark before the field-length guard as well:
     * every wide reject, even a short payload, restores r12 and rsp. */
    if(wide){
        b(&w,0x41);b(&w,0x54);b(&w,0x49);b(&w,0x89);b(&w,0xe4);
    }
    if(need){
        b(&w,0x48);b(&w,0x83);b(&w,0x7e);b(&w,0xf8);b(&w,need);
        branch(&w,0x82); /* jb: the actual record is too short */
    }
    if(wide){
        if(!extended(&w,a,nargs))return 0;
        live=1;
    }else for(unsigned i=0;i<a->size;i++){
        struct op x=a->code[i];
        if(x.kind<=3) {
            if(!x.kind||live>=3)return 0;
            if(x.kind==1){b(&w,0xb8+live);word(&w,x.value);}
            else {
                if(x.kind==2 && (!x.value||x.value>=nargs))return 0;
                if(x.kind==2) {
                    /* Read from the VM value stack, never from a user address. */
                    b(&w,0x4a);b(&w,0x8b);b(&w,0x84+(live<<3));b(&w,0xeb);
                    word(&w,8u*(x.value-nargs));
                } else {
                    b(&w,0x48);b(&w,0x8b);b(&w,0x86+(live<<3));word(&w,8*x.value);
                }
            }
            ++live;
            continue;
        }
        if(live<2||x.value)return 0;
        unsigned dst=live-2,src=live-1;
        b(&w,0x48);
        switch(x.kind) {
            case 21:case 62:b(&w,3);break;
            case 22:case 63:b(&w,0x2b);break;
            case 23:case 64:b(&w,15);b(&w,0xaf);break;
            case 61:b(&w,0x33);break;
            default:return 0;
        }
        b(&w,0xc0+(dst<<3)+src);
        if(x.kind>=62)branch(&w,0x80); /* jo */
        --live;
    }
    if(live!=1)return 0;
    b(&w,0xba);word(&w,1);b(&w,0xc3);
    unsigned reject=w.n;
    if(wide)restore_frame(&w);
    b(&w,0x31);b(&w,0xd2);b(&w,0xc3);
    for(unsigned i=0;i<w.branches;i++){
        uint32_t disp=reject-w.fix[i]-4;
        memcpy(w.code+w.fix[i],&disp,4);
    }
    /* Each path checks capacity before publication. Never write + execute. */
    if(w.n>4096)return 0;
    unsigned char *p=mmap(NULL,4096,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
    if(p==MAP_FAILED)return 0;
    memcpy(p,w.code,w.n);
    __builtin___clear_cache((char *)p,(char *)p+w.n);
    if(mprotect(p,4096,PROT_READ|PROT_EXEC)){
        munmap(p,4096);return 0;
    }
    ++pages;
    return (uintptr_t)p;
}
static void trace(const struct site *s,unsigned tag,const char *event,uint64_t hits){
    char msg[174];
    int n=snprintf(msg,sizeof msg,"B29 IC pc=%u event=%s tag=%u types=%u hits=%lu misses=%u pages=%u\n",
        s->pc,event,tag,s->count,(unsigned long)hits,s->misses,pages);
    if(n>0 && (size_t)n<sizeof msg){
        ssize_t z=write(STDERR_FILENO,msg,(size_t)n);(void)z;
    }
}
/* A miss or a promotion threshold. The normal hit path stays in the
 * call site's generated code. A fifth distinct variant closes the PIC. */
void kun2917_observe(struct site *s,const struct plan *p,unsigned key,unsigned pc) {
    if(!s||!p||!key||key>p->n||p->n>ARM_LIMIT||s->count>=WIDTH+1)return;
    unsigned tag=key-1;
    const struct arm *a=p->arms+tag;
    int saved=errno;
    s->pc=pc;
    unsigned i=0;
    while(i<s->count && s->key[i]!=key)++i;
    if(i==s->count) {
        ++s->misses;
        s->mask|=1u<<tag;
        if(i==WIDTH) {
            s->count=WIDTH+1;
            if(p->flags&1)trace(s,tag,"megamorphic",0);
        } else {
            s->entry[i]=(uintptr_t)p+a->offset;
            s->hits[i]=1;
            s->key[i]=key;
            ++s->count;
            if(p->flags&1)trace(s,tag,i?"polymorphic":"monomorphic",1);
        }
    } else if(s->hits[i]==32) {
        uintptr_t k=0;
        if((p->flags&2)&&p->hot&&a->size&&a->size<=OPS) {
            int valid=1;
            for(unsigned z=0;z<a->size;z++){
                unsigned kind=a->code[z].kind;
                if((p->flags&4)?(kind==3||kind==2):kind==6)valid=0;
            }
            if(valid)k=compile(a,p->nargs);
        }
        if(k) {
            s->kernel[i]=k; s->memo[i].fn=k;
            s->entry[i]=(uintptr_t)p+p->hot;
        }
        if(p->flags&1)trace(s,tag,k?"compile":"baseline",s->hits[i]);
    } else if(p->flags&1)trace(s,tag,s->kernel[i]?"hot-hit":"cache-hit",s->hits[i]);
    errno=saved;
}
