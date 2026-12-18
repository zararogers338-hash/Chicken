/* Exercise the CHN3 helper directly, including paths where declarations are
 * forged, there is insufficient room, or the collector must be consulted. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint64_t cell;
extern int kun25_json(cell *, cell *, unsigned);
enum { BEGIN=524289, END=1048576, BITMAP=55040, STR=BEGIN+5 };
static cell memory[END+1], backup[END+1], v[3];

static void mark(cell *m, unsigned p) {
    unsigned bit=p-(BEGIN-1);
    m[BITMAP+bit/64]|=UINT64_C(1)<<(bit%64);
}

static void init(cell *m,const char *src) {
    size_t n=strlen(src);
    memset(m,0,sizeof(memory));
    m[0]=100128;
    m[2]=m[40]=STR+n+1;
    m[25]=m[29]=1;
    m[26]=m[27]=n+6;
    m[BEGIN]=n+6;
    m[BEGIN+1]=1;
    m[STR]=n;
    mark(m,STR);
    for (size_t i=0;i<n;i++) m[STR+1+i]=(unsigned char)src[i];
    m[END]=UINT64_C(0x1234fedd87654321);
    v[0]=STR;
    v[1]=v[2]=0;
}

static void reject(cell *m,unsigned op) {
    cell original[3];
    memcpy(backup,m,sizeof(memory));
    memcpy(original,v,sizeof(v));
    assert(!kun25_json(m,v,op));
    assert(!memcmp(original,v,sizeof(v)) && !memcmp(backup,m,sizeof(memory)));
}

static void verify_heap(cell *m) {
    unsigned blocks=0,cells=0,free_count=0;
    assert(m[2]<END);
    for (unsigned p=BEGIN;p<m[2];p+=(unsigned)m[p]) {
        assert(m[p]>=6 && m[p]<=m[2]-p);
        unsigned bit=p+5-(BEGIN-1);
        int marked=(m[BITMAP+bit/64]>>(bit%64))&1;
        if (m[p+1]) {
            assert(marked && m[p+1]<=3 && m[p+5]<=m[p]-6);
            blocks++;
            cells+=(unsigned)m[p];
        } else {
            assert(!marked);
            free_count++;
        }
    }
    assert(m[25]==blocks && m[29]==blocks && m[26]==cells && m[27]==cells);
    assert(m[41]==free_count && m[40]==m[2]);
    assert(m[END]==UINT64_C(0x1234fedd87654321));
}

int main(void) {
    cell *m=memory;
    init(m,"{\"bird\":\"\\uD83D\\uDC14\",\"n\":-37}");
    assert(kun25_json(m,v,32)==1);
    cell result=v[0], d=m[result+2];
    assert(m[result-3]==6 && m[result+1]==0 && m[result+3]==0);
    assert(m[d]==8 && m[d+8]==3 && m[d-3]==127 && m[d+1]==STR);
    cell utf=m[m[d+7]+2];
    assert(m[utf]==4 && m[utf+1]==240 && m[utf+4]==148);
    v[0]=d; v[1]=0; v[2]=m[m[d+6]+3];
    assert(kun25_json(m,v,34)==1 && v[0]==2);
    v[0]=d; v[1]=2;
    assert(kun25_json(m,v,35)==1 && m[v[0]+2]==(cell)-37 && m[v[0]-3]==4);
    v[0]=STR;
    assert(kun25_json(m,v,33)==1 && v[0]==1);
    verify_heap(m);

    v[0]=d; v[1]=0; v[2]=UINT64_MAX;
    reject(m,34);
    v[0]=d; v[1]=2;
    m[m[d+2]+3]=UINT64_MAX;
    reject(m,35);
    v[0]=UINT64_MAX;
    reject(m,32);
    reject(m,33);
    reject(m,34);
    reject(m,35);
    init(m,"{\"x\":1,\"\\u0078\":2}");
    reject(m,32);
    assert(kun25_json(m,v,33)==1 && v[0]==0);
    init(m,"1");
    m[STR+1]=999;
    reject(m,32);
    init(m,"-5");
    m[33]=m[29]+1;
    reject(m,32);
    m[33]=0;
    m[32]=33999;
    reject(m,32);
    m[32]=0;
    m[2]=m[40]=END-1;
    reject(m,32);
    init(m,"true");
    m[41]=1;
    m[42]=63407;
    m[63407]=UINT64_MAX;
    reject(m,32);

    /* A coarse bin, plus its tail link and maximum. Growth splits it and
     * each header remains a valid KFC block; no end-of-arena change. */
    init(m,"[\"xy\",null,{},42]");
    unsigned h=(unsigned)m[2], span=8192, bin=63492;
    m[h]=span;
    m[2]=m[40]=h+span;
    m[41]=1;
    m[42]=bin;
    m[bin]=h;
    m[bin+52]=h+4;
    m[bin+104]=span;
    assert(kun25_json(m,v,32)==1 && m[2]==h+span);
    verify_heap(m);

    char large[4098];
    memset(large,' ',sizeof large);
    large[0]='0';
    large[4096]=0;
    init(m,large);
    assert(kun25_json(m,v,32)==1);
    verify_heap(m);
    large[4096]=' ';
    large[4097]=0;
    init(m,large);
    reject(m,32);
    puts("PASS: JSON direct native entry, result masks, KFC free-bin split, bounds, invalid state and unmodified fallback.");
}
