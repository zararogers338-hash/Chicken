/* Standalone x86-64 regression for the private B-29 JIT ABI.
 * cc -std=c11 -O2 -Wall -Wextra -Werror -Iseed tests/jit-frame2918.c -o check
 * Compile this file alone: it includes the implementation under test. */
#include "../seed/tier2917.c"
#include <assert.h>
#include <limits.h>
#include <signal.h>
#include <sys/wait.h>

struct result { uint64_t value,ok; };
extern struct result checked_call(uintptr_t fn,const uint64_t *fields,
                                  uint64_t *values,uint64_t end);
/* Convert System V arguments to the internal convention. A callee must
 * preserve the stack watermark, frame and VM registers on both exits. */
__asm__(
".text\n"
".globl checked_call\n"
".type checked_call,@function\n"
"checked_call:\n"
"  push %rbx\n  push %r12\n  push %r13\n  push %r14\n  push %r15\n"
"  mov %rdx,%rbx\n  mov %rcx,%r13\n  mov %rcx,%r15\n"
"  mov %rsp,%r14\n  mov $1234,%r12d\n"
"  sub $32,%rsp\n  mov %rbx,0(%rsp)\n  mov %rbp,8(%rsp)\n"
"  mov %rsi,16(%rsp)\n  mov %rdi,24(%rsp)\n"
"  call *%rdi\n"
"  lea 32(%rsp),%rcx\n  cmp %r14,%rcx\n  jne .Lframe_error\n"
"  cmp $1234,%r12\n  jne .Lframe_error\n"
"  cmp %r15,%r13\n  jne .Lframe_error\n"
"  cmp %rbx,0(%rsp)\n  jne .Lframe_error\n"
"  cmp %rbp,8(%rsp)\n  jne .Lframe_error\n"
"  cmp %rsi,16(%rsp)\n  jne .Lframe_error\n"
"  cmp %rdi,24(%rsp)\n  jne .Lframe_error\n"
"  add $32,%rsp\n  pop %r15\n  pop %r14\n  pop %r13\n  pop %r12\n  pop %rbx\n  ret\n"
".Lframe_error:\n  ud2\n"
".size checked_call, .-checked_call\n");

static unsigned checks;
static uint64_t args[14],record[65];
static uint64_t bits(double f) {uint64_t u;memcpy(&u,&f,8);return u;}
static void verify(uintptr_t fn,int valid,uint64_t expected) {
    uint64_t a[14],r[65];
    memcpy(a,args,sizeof a); memcpy(r,record,sizeof r);
    assert(fn);
    struct result got=checked_call(fn,record+1,args,12);
    assert(got.ok==(uint64_t)valid);
    if (valid) assert(got.value==expected);
    assert(!memcmp(args,a,sizeof a) && !memcmp(record,r,sizeof r));
    checks++;
}

static void short_record(void) {
    /* The length guard fails before the first field read. */
    struct arm wide={.size=3,.code={{3,2},{2,1},{65,0}}};
    uintptr_t fn=compile(&wide,2);
    record[0]=2;
    args[11]=3;
    verify(fn,0,0);
    record[0]=3; record[3]=39;
    verify(fn,1,13);
}

int main(void) {
    /* Isolate the pre-fix crash from the rest of the runner. */
    pid_t child=fork();
    assert(child>=0);
    if (!child) {short_record();_exit(0);}
    int status=0;
    assert(waitpid(child,&status,0)==child);
    if (!WIFEXITED(status) || WEXITSTATUS(status)) {
        fprintf(stderr,"FAIL: early length guard, signal=%d\n",
                WIFSIGNALED(status)?WTERMSIG(status):0);
        return 1;
    }
    short_record();
    struct arm narrow={.size=3,.code={{3,0},{2,1},{62,0}}};
    uintptr_t fn=compile(&narrow,2);
    record[0]=0;verify(fn,0,0);
    record[0]=1;record[1]=40;args[11]=2;verify(fn,1,42);
    record[1]=INT64_MAX;verify(fn,0,0);
    struct arm shared={.size=8,.code={{6,0},{1,3},{64,0},{4,0},
        {5,0},{5,0},{62,0},{4,1}}};
    assert(!compile(&shared,1)); /* no result */
    shared.code[8]=(struct op){5,1};
    shared.size=9;fn=compile(&shared,1);
    args[11]=7;verify(fn,1,42);
    args[11]=INT64_MAX;verify(fn,0,0);
    struct arm deep={.size=7,.code={{6,0},{6,1},{6,2},{6,3},{63,0},{64,0},{62,0}}};
    fn=compile(&deep,4);
    args[8]=4;args[9]=2;args[10]=22;args[11]=3;verify(fn,1,42);
    args[10]=(uint64_t)INT64_MIN;verify(fn,0,0);
    struct arm op={.size=3,.code={{6,0},{6,1},{65,0}}};
    for(unsigned kind=65;kind<=66;kind++) {
        op.code[2].kind=kind;fn=compile(&op,2);
        args[10]=(uint64_t)-17;args[11]=5;
        verify(fn,1,(uint64_t)(kind==65?-3:-2));
        args[11]=0;verify(fn,0,0);
        args[10]=(uint64_t)INT64_MIN;args[11]=UINT64_MAX;
        verify(fn,0,0);
    }
    op.code[2].kind=72;fn=compile(&op,2);
    args[10]=bits(21.0);args[11]=bits(0.5);verify(fn,1,bits(42.0));
    args[11]=bits(0.0);verify(fn,0,0);
    args[11]=bits(-0.0);verify(fn,0,0);
    args[11]=UINT64_C(0x7ff8000000000001);verify(fn,0,0);
    args[11]=bits(0.5);args[10]=UINT64_C(0x7fefffffffffffff);verify(fn,0,0);
    args[10]=UINT64_C(0xfff0000000000000);verify(fn,0,0);
    args[10]=bits(1.0);args[11]=bits(-2.0);verify(fn,1,bits(-0.5));
    for(unsigned kind=73;kind<=74;kind++) {
        op.code[2].kind=kind;fn=compile(&op,2);
        args[10]=bits(-1.0);args[11]=bits(0.0);
        verify(fn,1,kind==73);
        args[10]=bits(-0.0);verify(fn,1,kind==74);
        args[10]=UINT64_C(0x7ff0000000000000);verify(fn,0,0);
    }
    struct arm limit={0};
    for(unsigned i=0;i<12;i++){
        limit.code[limit.size++]=(struct op){1,100+i};
        limit.code[limit.size++]=(struct op){4,i};
    }
    limit.code[limit.size++]=(struct op){5,11};
    verify(compile(&limit,1),1,111);
    limit.code[limit.size-1].value=12;assert(!compile(&limit,1));
    limit.size=OPS+1;assert(!compile(&limit,1));
    assert(!compile(&op,0) && !compile(&op,11));
    struct arm invalid={.size=1,.code={{6,1}}};
    assert(!compile(&invalid,1));
    invalid.code[0]=(struct op){3,63};assert(!compile(&invalid,1));
    invalid.code[0]=(struct op){5,0};assert(!compile(&invalid,1));
    invalid.code[0]=(struct op){65,0};assert(!compile(&invalid,1));
    invalid.code[0]=(struct op){124,0};assert(!compile(&invalid,1));
    printf("PASS: %u JIT entry/exit comparisons, bounded locals, malformed descriptors and stack restoration.\n",checks);
    return 0;
}
