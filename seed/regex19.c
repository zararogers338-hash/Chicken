/* 0.19 std.regex: length-delimited UTF-8 over the checked system byte channel.
 * The Linux loader is only consulted when a pattern is first used. */
#define PCRE2_CODE_UNIT_WIDTH 8
#include <pcre2.h>
#include <dlfcn.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>

struct result { long value; unsigned long written; };
#define FUNCTIONS(F) \
 F(compile) F(code_free) F(get_error_message) F(match_data_create_from_pattern) \
 F(match_data_free) F(match_context_create) F(match_context_free) F(set_match_limit) \
 F(set_depth_limit) F(set_heap_limit) F(match) F(get_ovector_pointer) F(substitute)
#define DECLARE(name) static __typeof__(&pcre2_##name##_8) rx_##name;
FUNCTIONS(DECLARE)
#undef DECLARE
static __typeof__(&pcre2_jit_compile_8) optional_jit;
static char error[384];
static unsigned char output[65537];
/* The context contains only fixed ceilings. Captures and match data remain
 * request-local and are always released before leaving the service. */
static pcre2_match_context *limits;
static int workspace17,filter18;

static int load_engine(void) {
    static int status;
    if (status) return status > 0;
    status = -1;
    void *h = dlopen("libpcre2-8.so.0", RTLD_NOW | RTLD_LOCAL);
    if (!h) return 0;
#define LOAD(name) rx_##name = dlsym(h, "pcre2_" #name "_8"); if (!rx_##name) { dlclose(h); return 0; }
    FUNCTIONS(LOAD)
#undef LOAD
    const char *mode=getenv("KUN_REGEX_JIT");
    if(!mode || strcmp(mode,"off"))optional_jit=dlsym(h,"pcre2_jit_compile_8");
    const char *work=getenv("KUN_REGEX_WORKSPACE");
    workspace17=!work || strcmp(work,"off");
    const char *filter=getenv("KUN_REGEX_FILTER");
    filter18=!filter || strcmp(filter,"off");
    status = 1;
    return 1;
}

static struct result fail(const char *reason) {
    snprintf(error, sizeof error, "%s", reason);
    return (struct result){-1, 0};
}

static struct result explain(int code, size_t off, int syntax) {
    unsigned char detail[260] = {0};
    if (rx_get_error_message(code, detail, sizeof detail) < 0)
        snprintf((char *)detail, sizeof detail, "PCRE2 error %d", code);
    if (syntax) snprintf(error, sizeof error, "pattern byte %zu: %s", off, detail);
    else snprintf(error, sizeof error, "%s", detail);
    return (struct result){-1, 0};
}

static uint32_t length(const unsigned char *p) {
    uint32_t n;
    memcpy(&n, p, sizeof n);
    return n;
}

/* Only short, flat, positive character classes, ASCII literals and
 * finite alternatives can use optional JIT. No repetition, recursion,
 * escapes, verbs, user-supplied match controls or variable-length lookaround.
 * Everything else retains the interpreter's depth, heap and match limits. */
static int flat_pattern(const unsigned char *p,size_t n) {
    if(!n||n>512)return 0;
    unsigned in_class=0,items=0,atoms=0,branches=1;
    for (size_t i=0;i<n;i++) {
        unsigned x=p[i];
        if((x>='a'&&x<='z')||(x>='A'&&x<='Z')||(x>='0'&&x<='9')||x==' '||x=='_'){
            if(in_class)items++;else atoms++;
        } else if(x=='['&&!in_class){in_class=1;items=0;}
        else if(x==']'&&in_class&&items){in_class=0;atoms++;}
        else if(x=='|'&&!in_class&&atoms){if(++branches>32)return 0;atoms=0;}
        else return 0;
    }
    return !in_class && atoms;
}

/* Bounded LRU of compiled UTF-8 patterns. Only immutable limits are shared.
 * Capture data is per request. A fork gets an independent copy. Syntax failures never
 * enter the cache. JIT is limited to the flat subset above. */
enum { CACHE14 = 16 };
struct cached_pattern {
    size_t len;
    uint32_t options;
    uint64_t age;
    unsigned char key[4096];
    pcre2_code *re;
};
static struct cached_pattern patterns[CACHE14];
static uint64_t epoch;
static pcre2_code *cached_compile(const unsigned char *s,size_t n,uint32_t flags,
                                  int *error_code,PCRE2_SIZE *off) {
    unsigned slot=0;
    for(unsigned i=0;i<CACHE14;i++) {
        struct cached_pattern *a=patterns+i;
        if(a->re && a->len==n && a->options==flags && !memcmp(a->key,s,n)) {
            a->age=++epoch;
            return a->re;
        }
        if(a->age<patterns[slot].age)slot=i;
    }
    pcre2_code *value=rx_compile(s,n,flags,error_code,off,NULL);
    if(value) {
        if(optional_jit && flat_pattern(s,n)) (void)optional_jit(value,PCRE2_JIT_COMPLETE);
        struct cached_pattern *a=patterns+slot;
        if(a->re)rx_code_free(a->re);
        a->re=value;
        a->age=++epoch;
        a->len=n;
        a->options=flags;
        memcpy(a->key,s,n);
    }
    return value;
}

#include "regex_filter2918.inc"

struct result kun_regex(unsigned op, unsigned arg, unsigned char *buf, unsigned long cap) {
    if (op == 47) {
        size_t n = strlen(error);
        if (n > cap) n = cap;
        memcpy(buf, error, n);
        return (struct result){(long)n, n};
    }
    error[0] = 0;
    if (op < 40 || op > 46 || cap < 12 || cap > 65536) return fail("invalid regex request");
    size_t pn = length(buf), sn = length(buf+4), rn = length(buf+8);
    if (pn > 4096 || pn + sn + rn > cap-12) return fail("regex size limit");
    if (!load_engine()) return fail("PCRE2 is unavailable (libpcre2-8.so.0)");
    unsigned char *pattern = buf+12, *text = pattern+pn, *replacement = text+sn;
    int code;
    PCRE2_SIZE off;
    uint32_t options = PCRE2_UTF | PCRE2_UCP | PCRE2_NEVER_BACKSLASH_C;
    if (op == 42) options |= PCRE2_ANCHORED | PCRE2_ENDANCHORED;
    pcre2_code *re = cached_compile(pattern, pn, options, &code, &off);
    if (!re) return explain(code, off, 1);
    struct result result = {0,0};
    pcre2_match_data *md = rx_match_data_create_from_pattern(re, NULL);
    pcre2_match_context *ctx=limits?limits:rx_match_context_create(NULL);
    if (!md || !ctx) {
        result = fail("regex allocation failed");
        goto done;
    }
    if(!limits) {
        rx_set_match_limit(ctx, 250000);
        rx_set_depth_limit(ctx, 500);
        rx_set_heap_limit(ctx, 4096);
        if(workspace17)limits=ctx;
    }
    if (op == 46 && filter18) {
        long found=count18(re,md,ctx,pattern,pn,text,sn);
        if(found>=0) { result.value=found; goto done; }
    }
    if (op == 40) {
        result.value = 1;
    } else if (op >= 44) {
        size_t size = cap+1; /* PCRE2 adds a terminator. Never copy it to Kun. */
        uint32_t flags = op == 44 ? 0 : PCRE2_SUBSTITUTE_GLOBAL;
        /* Count requests need only the number of substitutions. Ask PCRE2
         * to omit unchanged bytes; older shared libraries can decline. */
#ifdef PCRE2_SUBSTITUTE_REPLACEMENT_ONLY
        if(op==46 && workspace17)flags|=PCRE2_SUBSTITUTE_REPLACEMENT_ONLY;
#endif
        int rc = rx_substitute(re, text, sn, 0, flags, md, ctx,
                               replacement, op == 46 ? 0 : rn, output, &size);
#ifdef PCRE2_SUBSTITUTE_REPLACEMENT_ONLY
        if(rc==PCRE2_ERROR_BADOPTION && (flags&PCRE2_SUBSTITUTE_REPLACEMENT_ONLY)) {
            size=cap+1;
            rc=rx_substitute(re,text,sn,0,PCRE2_SUBSTITUTE_GLOBAL,md,ctx,replacement,0,output,&size);
        }
#endif
        if (rc < 0) {
            result = rc == PCRE2_ERROR_NOMEMORY ? fail("regex output exceeds buffer") : explain(rc, 0, 0);
        } else if (op == 46) {
            result.value = rc;
        } else if (size <= cap) {
            memcpy(buf, output, size);
            result = (struct result){(long)size, size};
        } else result = fail("regex output exceeds buffer");
    } else {
        int rc = rx_match(re, text, sn, 0, 0, md, ctx);
        if (rc == PCRE2_ERROR_NOMATCH) {
            if (op == 43) result = fail("no match");
        } else if (rc < 0) {
            result = explain(rc, 0, 0);
        } else {
            PCRE2_SIZE *spans = rx_get_ovector_pointer(md);
            if (op == 41) result.value = (long)spans[0]+1; /* reserve zero for no match */
            else if (op == 42) result.value = 1;
            else if (arg >= (unsigned)rc || spans[arg*2] == PCRE2_UNSET) {
                result = fail("capture not present");
            } else {
                size_t a = spans[arg*2], b = spans[arg*2+1];
                if (b < a || b > sn) result = fail("invalid capture");
                else {
                    memmove(buf, text+a, b-a);
                    result = (struct result){(long)(b-a),b-a};
                }
            }
        }
    }
done:
    if (ctx && ctx!=limits) rx_match_context_free(ctx);
    if (md) rx_match_data_free(md);
    return result;
}
