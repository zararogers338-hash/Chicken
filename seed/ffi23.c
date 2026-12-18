/* 0.23 | Kun's checked, process-local C interface on Linux x86-64.
 * Libraries are trusted native code. The checks below guard ABI mistakes,
 * not hostile libraries. No guest word is accepted as a host pointer.
 * The first four bytes of a request hold a little-endian opaque handle. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <ffi.h>
#include <float.h>
#include <limits.h>
#include <link.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include "handles.h"

struct result { long value; unsigned long written; };
enum { OPEN=64, CLOSE, BIND, ARG, CALL, RELEASE, ERROR, INVALID };
enum { MAX_LIBS=16, MAX_FUNCS=128, MAX_ARGS=16, MAX_PACKET=65536,
       MAX_TEXT=MAX_PACKET-4, MAX_NAME=127, MAX_SIG=96 };
enum kind { NONE, I32, I64, F32, F64, STR, VOID };
union value {
    int32_t i32;
    int64_t i64;
    float f32;
    double f64;
    char *str;
    ffi_sarg promoted;
};
struct library { unsigned id; void *dl; int math; };
struct binding {
    unsigned id;
    struct library *library;
    void (*address)(void);
    ffi_cif cif;
    enum kind result, kinds[MAX_ARGS];
    ffi_type *types[MAX_ARGS];
    union value values[MAX_ARGS];
    unsigned argc, supplied;
    size_t text_len[MAX_ARGS], text_total;
};
static struct library libs[MAX_LIBS];
static struct binding functions[MAX_FUNCS];
static unsigned next_id;
static pid_t owner;
static char issue[384];
static void *backend;
static __typeof__(&ffi_prep_cif) prepare;
static __typeof__(&ffi_call) invoke;
static ffi_type *types[VOID+1];

static struct result number(long value) { return (struct result){value,0}; }
static struct result fail(const char *msg) {
    snprintf(issue, sizeof issue, "%s", msg);
    return number(-1);
}

static int init_backend(void) {
    if (backend) return 1;
    void *h = dlopen("libffi.so.8", RTLD_NOW | RTLD_LOCAL);
    if (!h) return 0;
    prepare = (__typeof__(prepare))dlsym(h,"ffi_prep_cif");
    invoke = (__typeof__(invoke))dlsym(h,"ffi_call");
    types[I32] = dlsym(h,"ffi_type_sint32");
    types[I64] = dlsym(h,"ffi_type_sint64");
    types[F32] = dlsym(h,"ffi_type_float");
    types[F64] = dlsym(h,"ffi_type_double");
    types[STR] = dlsym(h,"ffi_type_pointer");
    types[VOID] = dlsym(h,"ffi_type_void");
    if (!prepare || !invoke) { dlclose(h); return 0; }
    for (int i=I32; i<=VOID; ++i)
        if (!types[i]) { dlclose(h); return 0; }
    backend=h;
    return 1;
}

static struct library *library(unsigned id) {
    if (id && !kun_id_has(id, KUN_LIBRARY)) return NULL;
    for (int i=0; i<MAX_LIBS; ++i) if (libs[i].id==id) return &libs[i];
    return NULL;
}

static struct binding *binding(unsigned id) {
    if (id && !kun_id_has(id, KUN_FUNCTION)) return NULL;
    for (int i=0; i<MAX_FUNCS; ++i) if (functions[i].id==id) return &functions[i];
    return NULL;
}

static void clear(struct binding *f) {
    for (unsigned i=0; i<f->argc; ++i) {
        if (f->kinds[i]==STR) free(f->values[i].str);
        f->values[i]=(union value){0};
        f->text_len[i]=0;
    }
    f->text_total=0;
    f->supplied=0;
}

/* Kun strings can contain arbitrary bytes. C strings here must be UTF-8
 * without an embedded NUL, including library paths. */
static int text_ok(const unsigned char *p, size_t n) {
    while (n) {
        unsigned x=*p++; --n;
        if (!x) return 0;
        if (x<128) continue;
        if (x<194 || x>244) return 0;
        unsigned k=x<224?1:x<240?2:3;
        if (n<k || (x==224 && *p<160) || (x==237 && *p>159) ||
            (x==240 && *p<144) || (x==244 && *p>143)) return 0;
        n-=k;
        while (k--) if ((*p++ & 192)!=128) return 0;
    }
    return 1;
}

static struct result load_library(const unsigned char *p, size_t n) {
    char path[4096];
    if (!n || n>=sizeof path || !text_ok(p,n)) return fail("expected UTF-8 library path");
    memcpy(path,p,n); path[n]=0;
    int math=!strcmp(path,"libm.so.6");
    if (!math && (n<4 || strcmp(path+n-3,".so") ||
        (path[0]!='/' && strncmp(path,"./",2)) || strchr(path,'$')))
        return fail("use libm.so.6 or an explicit ./path.so or /path.so");
    struct library *lib=library(0);
    if (!lib || !kun_id_available(next_id)) return fail("library limit reached");
    if (!init_backend()) return fail("libffi.so.8 unavailable");
    void *dl=dlopen(path,RTLD_NOW|RTLD_LOCAL);
    if (!dl) return fail("cannot load shared library or one of its dependencies");
    *lib=(struct library){kun_new_id(KUN_LIBRARY, &next_id),dl,math};
    return number(lib->id);
}

static enum kind parse_type(const char **src) {
    static const char *const names[]={NULL,"i32","i64","f32","f64","str","void"};
    for (int k=I32; k<=VOID; ++k) {
        size_t n=strlen(names[k]);
        if (strncmp(*src,names[k],n)==0) { *src+=n; return (enum kind)k; }
    }
    return NONE;
}

static int parse_signature(struct binding *f, const char *p) {
    if (*p++!='(') return 0;
    if (*p!=')') for (;;) {
        if (f->argc>=MAX_ARGS) return 0;
        enum kind k=parse_type(&p);
        if (k==NONE || k==VOID) return 0;
        f->types[f->argc]=types[k];
        f->kinds[f->argc++]=k;
        if (*p!=',') break;
        ++p;
    }
    if (strncmp(p,")->",3)) return 0;
    p+=3;
    f->result=parse_type(&p);
    return *p==0 && f->result!=NONE && f->result!=STR;
}

static const char *math_signature(const char *name) {
    static const char *const unary[]={"sin","cos","tan","asin","acos","atan",
        "sinh","cosh","tanh","sqrt","cbrt","exp","exp2","log","log2","log10",
        "fabs","floor","ceil","trunc","round",NULL};
    static const char *const binary[]={"pow","hypot","atan2","fmod","fmin","fmax",NULL};
    for (int i=0; unary[i]; ++i) if (!strcmp(name,unary[i])) return "(f64)->f64";
    for (int i=0; binary[i]; ++i) if (!strcmp(name,binary[i])) return "(f64,f64)->f64";
    return NULL;
}

/* For user libraries, require the exact function and signature object to
 * be defined by this ELF file, not a dependency reached through dlsym. */
static int defined_here(struct library *lib, const char *name, void *ptr,
                        unsigned type, size_t size) {
    struct link_map *map;
    Dl_info info;
    void *extra=NULL;
    if (!ptr || dlinfo(lib->dl,RTLD_DI_LINKMAP,&map)!=0 ||
        !dladdr1(ptr,&info,&extra,RTLD_DL_SYMENT) || !extra) return 0;
    const ElfW(Sym) *symbol=extra;
    return info.dli_fbase==(void *)map->l_addr && info.dli_saddr==ptr &&
           info.dli_sname && !strcmp(info.dli_sname,name) &&
           ELF64_ST_TYPE(symbol->st_info)==type && (!size || symbol->st_size==size);
}

static struct result bind_function(struct library *lib, unsigned name_len,
                                   const unsigned char *p, size_t n) {
    if (!name_len || name_len>MAX_NAME || name_len>=n ||
        n-name_len>MAX_SIG || memchr(p,0,n)) return fail("invalid symbol or signature size");
    for (unsigned i=0; i<name_len; ++i) {
        unsigned c=p[i];
        if (!((c>='a' && c<='z') || (c>='A' && c<='Z') ||
              c=='_' || (i && c>='0' && c<='9'))) return fail("expected C symbol name");
    }
    char name[MAX_NAME+1],sig[MAX_SIG+1];
    memcpy(name,p,name_len); name[name_len]=0;
    memcpy(sig,p+name_len,n-name_len); sig[n-name_len]=0;
    struct binding *f=binding(0);
    if (!f || !kun_id_available(next_id)) return fail("binding limit reached");
    *f=(struct binding){0};
    if (!parse_signature(f,sig)) return fail("invalid signature or unsupported C type");
    if (lib->math) {
        const char *expected=math_signature(name);
        if (!expected || strcmp(expected,sig)) return fail("unsupported libm symbol or signature");
    } else {
        char exported[sizeof "kun_ffi_sig_"+MAX_NAME];
        snprintf(exported,sizeof exported,"kun_ffi_sig_%s",name);
        void *tag=dlsym(lib->dl,exported);
        if (!defined_here(lib,exported,tag,STT_OBJECT,strlen(sig)+1) ||
            memcmp(tag,sig,strlen(sig)+1)) return fail("missing or mismatched kun_ffi_sig_ declaration");
    }
    void *fn=dlsym(lib->dl,name);
    if (!fn || (!lib->math && !defined_here(lib,name,fn,STT_FUNC,0)))
        return fail("function not found in this library");
    if (prepare(&f->cif,FFI_DEFAULT_ABI,f->argc,types[f->result],f->types)!=FFI_OK)
        return fail("libffi rejected signature");
    f->address=FFI_FN(fn);
    f->library=lib;
    f->id=kun_new_id(KUN_FUNCTION, &next_id);
    return number(f->id);
}

static struct result argument_error(struct binding *f, const char *why) {
    clear(f);
    return fail(why);
}

/* Signed integers use bit 63 + (-1-value) for negative values. This avoids
 * overflow in Kun even for INT64_MIN. Floating point is finite binary64. */
static struct result argument(struct binding *f, unsigned arg, const unsigned char *p, size_t n) {
    unsigned pos=arg&16383, category=arg>>14;
    if (!pos || pos>f->argc) return argument_error(f,"argument index out of range");
    unsigned i=pos-1;
    enum kind k=f->kinds[i];
    uint64_t bits;
    if (category==2 && k==STR) {
        if (n>MAX_TEXT || f->text_total-f->text_len[i]>MAX_TEXT-n || !text_ok(p,n))
            return argument_error(f,"expect UTF-8 without NUL, at most 65532 bytes per call");
        char *copy=malloc(n+1);
        if (!copy) return argument_error(f,"cannot allocate text argument");
        memcpy(copy,p,n);
        copy[n]=0;
        free(f->values[i].str);
        f->text_total=f->text_total-f->text_len[i]+n;
        f->text_len[i]=n;
        f->values[i].str=copy;
    } else if (category==0 && n==8 && (k==I32 || k==I64)) {
        memcpy(&bits,p,8);
        int64_t value=(int64_t)(bits&INT64_MAX);
        if (bits>>63) value=-1-value;
        if (k==I32) {
            if (value<INT32_MIN || value>INT32_MAX) return argument_error(f,"i32 argument out of range");
            f->values[i].i32=(int32_t)value;
        } else f->values[i].i64=value;
    } else if (category==1 && n==8 && (k==F32 || k==F64)) {
        memcpy(&bits,p,8);
        double value;
        memcpy(&value,&bits,8);
        if (!isfinite(value)) return argument_error(f,"expected finite float");
        if (k==F32) {
            if (value>FLT_MAX || value < -FLT_MAX) return argument_error(f,"f32 argument out of range");
            f->values[i].f32=(float)value;
        } else f->values[i].f64=value;
    } else return argument_error(f,"argument type differs from bound signature");
    f->supplied |= 1u<<i;
    return number(0);
}

static struct result call_function(struct binding *f, unsigned category, unsigned char *buf, size_t n) {
    if (n<8) return argument_error(f,"invalid result buffer");
    if ((f->result==VOID?2u:f->result==I64||f->result==I32?0u:1u)!=category)
        return argument_error(f,"call type differs from bound signature");
    if (f->supplied!=(1u<<f->argc)-1) return argument_error(f,"set every argument before calling");
    void *argv[MAX_ARGS];
    for (unsigned i=0; i<f->argc; ++i) argv[i]=&f->values[i];
    union value ret={0};
    invoke(&f->cif,f->address,&ret,argv);
    clear(f);
    uint64_t bits=0;
    if (category==0) {
        int64_t x=f->result==I32?(int32_t)ret.promoted:ret.i64;
        bits=x<0 ? ((uint64_t)(-1-x)|(UINT64_C(1)<<63)) : (uint64_t)x;
    } else if (category==1) {
        double x=f->result==F32?(double)ret.f32:ret.f64;
        if (!isfinite(x)) return fail("non-finite result");
        memcpy(&bits,&x,8);
    }
    memcpy(buf,&bits,8);
    return (struct result){0,8};
}

struct result kun_ffi(unsigned op, unsigned arg, unsigned char *buf, unsigned long capacity) {
    if (op==ERROR) {
        size_t n=strlen(issue);
        if (n>capacity) n=capacity;
        memcpy(buf,issue,n);
        return (struct result){(long)n,n};
    }
    issue[0]=0;
    if (capacity<4 || capacity>MAX_PACKET || arg>65535 || op<OPEN || op>INVALID)
        return fail("invalid FFI packet");
    unsigned id;
    memcpy(&id,buf,4);
    const unsigned char *p=buf+4;
    size_t n=capacity-4;
    pid_t self=getpid();
    if (owner && owner!=self) {
        for (unsigned i=0; i<MAX_LIBS; ++i)
            if (libs[i].id) return fail("close libraries before task.fork");
    }
    owner=self;
    if (op==OPEN && !id) return load_library(p,n);
    if (!id) return fail("invalid FFI argument");
    if (op==CLOSE || op==BIND) {
        struct library *lib=library(id);
        if (!lib) return fail("invalid or closed library handle");
        if (op==BIND) return bind_function(lib,arg,p,n);
        for (unsigned i=0; i<MAX_FUNCS; ++i)
            if (functions[i].id && functions[i].library==lib)
                return fail("release bound functions before closing");
        if (dlclose(lib->dl)!=0) return fail("library close failed");
        *lib=(struct library){0};
        return number(0);
    }
    struct binding *f=binding(id);
    if (!f) return fail("invalid or released function handle");
    if (op==ARG) return argument(f,arg,p,n);
    if (op==CALL) return call_function(f,arg,buf,capacity);
    if (op==RELEASE && arg<=1) {
        clear(f);
        if (!arg) *f=(struct binding){0};
        return number(0);
    }
    return argument_error(f,"invalid FFI argument");
}
