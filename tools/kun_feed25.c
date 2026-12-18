/* Direct assembly of the high-level compiler's Feed into CHV1.
 * Standalone units only. On any unrecognized form, the driver runs the
 * canonical Chicken frontends for authoritative diagnostics. */
#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

enum { CAP=262144, LOCAL=8192, BUCKETS=16384, MAX_SOURCE=131072 };
static const char *const names[] = {
    "", "INC","DOUBLE","COUNT","SING","DEC","ZERO","BEGIN","END","RIGHT","LEFT","LISTEN",
    "", "", "", "",
    "LIT","LOAD","STORE","GET","PUT","ADD","SUB","MUL","DIV","MOD","EQ","LT","JMP",
    "JZ","CALL","RET","READ","WRITE","DUP","DROP","PRINT","HALT","LABEL","ERR",
    "FDREAD","TLOAD","TSTORE","FDR","HALTV","","","OPEN","PIX","SHOW","KEY","TICKS",
    "WAIT","FHASH","CLOSE","FOPENR","FNEW","FWRITE","FCLOSE","FREADN","FWRITN",
    "XOR","IADD","ISUB","IMUL","IDIV","IMOD","ILT","IPRINT","FADD","FSUB","FMUL",
    "FDIV","FLT","FEQ","FPRINT","ITOF","FTOI","UTOF","FTOU"
};
static unsigned char bytes[4+CAP*5];
static unsigned labels[LOCAL*2], words[BUCKETS], nwords;
static char table[LOCAL][33];
static uint8_t opcodes[256];

static uint32_t hash(const char *p) {
    uint32_t h=2166136261u;
    for (;*p;p++) h=(h^(unsigned char)*p)*16777619u;
    return h;
}
static int opcode(const char *s) {
    unsigned b=hash(s)&255;
    while (opcodes[b]) {
        if (!strcmp(names[opcodes[b]],s)) return opcodes[b];
        b=(b+1)&255;
    }
    return -1;
}
static int number(const char *s,uint32_t *val) {
    uint64_t n=0;
    if (!*s) return 0;
    for (;*s;s++) {
        if (*s<'0' || *s>'9') return 0;
        n=n*10+(*s-'0');
        if (n>UINT32_MAX) return 0;
    }
    *val=(uint32_t)n;
    return 1;
}
static int symbol(const char *s,uint32_t *val) {
    if (*s=='@') {
        if (!number(s+1,val) || *val>=LOCAL) return 0;
        *val+=LOCAL;
        return 1;
    }
    size_t n=strlen(s);
    if (!n || n>32) return 0;
    for (size_t i=0;i<n;i++) if (s[i]<33 || s[i]>126) return 0;
    unsigned b=hash(s)&(BUCKETS-1);
    while (words[b]) {
        if (!strcmp(table[words[b]-1],s)) { *val=words[b]-1; return 1; }
        b=(b+1)&(BUCKETS-1);
    }
    if (nwords>=LOCAL) return 0;
    *val=nwords;
    memcpy(table[nwords],s,n+1);
    words[b]=++nwords;
    return 1;
}
static int assemble(void) {
    char line[512];
    unsigned pc=0, level=0;
    memcpy(bytes,"CHV1",4);
    for (unsigned n=1;n<sizeof names/sizeof names[0];n++) if (*names[n]) {
        unsigned b=hash(names[n])&255;
        while (opcodes[b]) b=(b+1)&255;
        opcodes[b]=(uint8_t)n;
    }
    while (fgets(line,sizeof line,stdin)) {
        if (!strchr(line,'\n')) return 65; /* also rejects embedded NUL */
        char *cr=strchr(line,'\r');
        if (cr && cr[1]!='\n') return 65;
        line[strcspn(line,"#\r\n")]=0;
        char *seq=NULL;
        const char *s=strtok_r(line," \t",&seq);
        if (!s) continue;
        int op=opcode(s);
        if (op<0) return 65;
        const char *a=strtok_r(NULL," \t",&seq);
        if (a && strtok_r(NULL," \t",&seq)) return 65;
        uint32_t v=0;
        if ((op>=28 && op<=30) || op==38) {
            if (!a || !symbol(a,&v)) return 65;
            if (op==38) {
                if (labels[v]) return 65;
                labels[v]=pc+1;
                continue;
            }
        } else if ((op>=16 && op<=18) || op==37 || op==40) {
            if (!a || !number(a,&v)) return 65;
            if ((op==37 && v>255) || (op==40 && v>1023) ||
                ((op==17 || op==18) && v>=4194304)) return 65;
        } else if (a) return 65;
        if (op==7) level++;
        if (op==8) { if (!level) return 65; level--; }
        if (pc>=CAP-1) return 65;
        bytes[pc*5+4]=(uint8_t)op;
        memcpy(bytes+pc*5+5,&v,4);
        pc++;
    }
    if (ferror(stdin) || level) return 65;
    for (unsigned i=0;i<pc;i++) {
        if (bytes[i*5+4]>=28 && bytes[i*5+4]<=30) {
            uint32_t v;
            memcpy(&v,bytes+i*5+5,4);
            if (!labels[v]) return 65;
            v=labels[v]-1;
            memcpy(bytes+i*5+5,&v,4);
        }
    }
    bytes[pc*5+4]=37;
    size_t n=(pc+1)*5+4;
    return fwrite(bytes,1,n,stdout)==n && !fflush(stdout)?0:74;
}

/* A conservative selector, not a second Kun grammar. Fall through to
 * kun_expand.py for streams, complex syntax and anything uncertain. */
static int letter(unsigned char c) {
    return (c>='a' && c<='z') || (c>='A' && c<='Z') || c=='_';
}
static int idchar(unsigned char c) { return letter(c) || (c>='0' && c<='9'); }
static int plain(void) {
    static unsigned char src[MAX_SOURCE+2];
    struct stat st;
    if (fstat(0,&st)<0 || !S_ISREG(st.st_mode) || st.st_size<=0 ||
        st.st_size>MAX_SOURCE || lseek(0,0,SEEK_CUR)!=0 ||
        pread(0,src,(size_t)st.st_size,0)!=st.st_size) return 1;
    size_t n=(size_t)st.st_size,i=0;
    char history[4]={0};
    while (i<n) {
        unsigned char c=src[i++], next=src[i];
        if (c==' ' || c=='\r' || c=='\t' || c=='\n') continue;
        if (c=='#' || (c=='/' && next=='/')) {
            while (i<n && src[i]!='\n') i++;
            continue;
        }
        if (c=='/' && next=='*') {
            i++;
            while (i<n && !(src[i]=='*' && src[i+1]=='/')) i++;
            if (i>=n) return 1;
            i+=2;
            continue;
        }
        char token=(char)c;
        if (c=='"') {
            while (i<n && src[i]!='"') {
                if (src[i]=='\\') i++;
                i++;
            }
            if (i>=n) return 1;
            i++;
        } else if (letter(c)) {
            size_t a=i-1;
            while (i<n && idchar(src[i])) i++;
            size_t len=i-a;
            const unsigned char *w=src+a;
#define IS(x) (len==sizeof(x)-1 && !memcmp(w,x,len))
            if (IS("async") || IS("await") || IS("spawn") || IS("yield") ||
                IS("impl") || IS("interface") || IS("for") || IS("Fn")) return 1;
            if (history[3]=='S' && c>='A' && c<='Z') return 1;
            if (IS("struct")) token='S';
            else if (IS("fn")) token='F';
            else if (IS("Ok") || IS("Err") || IS("Some")) token='V';
            else token='I';
#undef IS
        } else if (c=='?' || (c=='[' && history[3]=='=') ||
                   (c=='<' && history[2]=='F')) return 1;
        else if (c=='=' && next=='>') {
            if (memcmp(history,"V(I)",4)) return 1;
            i++;
        }
        memmove(history,history+1,3);
        history[3]=token;
    }
    return 0;
}

/* CHN3 covers bytecode and machine instructions in one byte stream. */
static int checksum(void) {
    uint64_t value=UINT64_C(0xcbf29ce484222325);
    unsigned char data[16384];
    size_t n;
    while ((n=fread(data,1,sizeof data,stdin))!=0) {
        for (size_t i=0;i<n;i++) value=(value^data[i])*UINT64_C(0x100000001b3);
    }
    if (ferror(stdin) || fwrite(&value,1,sizeof value,stdout)!=sizeof value || fflush(stdout)) return 74;
    return 0;
}

int main(int argc,char **argv) {
    if (argc==2 && !strcmp(argv[1],"--checksum")) return checksum();
    if (argc==2 && !strcmp(argv[1],"--plain")) return plain();
    if (argc!=1) return 64;
    return assemble();
}
