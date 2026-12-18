/* Direct byte-level tests of projection and navigation. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef unsigned char byte;
typedef uint64_t cell;
extern int kun25_json(cell *, cell *, unsigned);
extern int kun26_pointer(const byte *,size_t);
extern int kun26_select(const byte *,size_t,const byte *,size_t,unsigned,
                        byte *,size_t,size_t *,int64_t *);
extern void *kun26_document(const byte *,size_t);
extern int kun26_lookup(const void *,const byte *,size_t,unsigned,
                        byte *,size_t,size_t *,int64_t *);
extern void kun26_free(void *);

static const char record[]=
    "{\"~0\":1,\"~\":2,\"/\":3,\"\":{\"a/b\":[0,{\"\\u9e1f\":\"游隼\\ud83d\\udc14\"}]},"
    "\"n\":[-9223372036854775808,9223372036854775807,-9223372036854775809,"
    "9223372036854775808,2.0,1e2],\"a\\u0000\":\"X\\u0000Y\"}";

static int select_number(const char *src,const char *path,int64_t *num) {
    size_t result;
    return kun26_select((const byte *)src,strlen(src),(const byte *)path,strlen(path),
                         3,NULL,0,&result,num);
}

static void project_tests(void) {
    int64_t n=41;
    size_t total=0;
    byte out[256]={0};
    assert(select_number(record,"/~0",&n)==0 && n==2);
    assert(select_number(record,"/~00",&n)==0 && n==1);
    assert(select_number(record,"/~1",&n)==0 && n==3);
    assert(select_number(record,"/n/0",&n)==0 && n==INT64_MIN);
    assert(select_number(record,"/n/1",&n)==0 && n==INT64_MAX);
    assert(select_number(record,"/n/2",&n)==-4);
    assert(select_number(record,"/n/3",&n)==-4);
    assert(select_number(record,"/n/4",&n)==-4);
    assert(select_number(record,"/n/5",&n)==-4);
    assert(select_number(record,"/n/01",&n)==-3);
    assert(select_number(record,"/n/-",&n)==-3);
    assert(select_number(record,"/n/18446744073709551617",&n)==-3);
    assert(select_number(record,"/bad~2",&n)==-2);
    assert(select_number(record,"/missing/~",&n)==-2);
    assert(select_number(record,"bad",&n)==-2);
    assert(select_number(record,"/\xc0\x80",&n)==-2);
    assert(select_number(record,"/empty",&n)==-3);
    assert(select_number(" -42 ","",&n)==0 && n==-42);
    assert(select_number("{\"id\":23}X","/id",&n)==-1);
    assert(select_number("{\"id\":23,\"a\":0,\"\\u0061\":1}","/id",&n)==-1);
    assert(select_number("{\"id\":23,\"s\":\"\\udfff\"}","/id",&n)==-1);
    assert(select_number("{\"id\":23,\"s\":\"\xF4\x90\x80\x80\"}","/id",&n)==-1);
    assert(kun26_pointer(NULL,0)==1 && kun26_pointer((const byte*)"/~",2)==0);
    assert(kun26_pointer((const byte*)"/\xf0\x90\x80\x80",5)==1);
    byte source[sizeof record];
    memcpy(source,record,sizeof record);
    void *doc=kun26_document(source,sizeof record-1);
    assert(doc);
    memset(source,0,sizeof source);
    const byte path[]="//a~1b/1/鸟";
    assert(kun26_lookup(doc,path,sizeof path-1,2,out,sizeof out,&total,&n)==0);
    assert(total==strlen("游隼🐔") && !memcmp(out,"游隼🐔",total));
    assert(kun26_lookup(doc,path,sizeof path-1,1,out,sizeof out,&total,&n)==0);
    assert(total==strlen("\"游隼\\ud83d\\udc14\"") && !memcmp(out,"\"游隼\\ud83d\\udc14\"",total));
    assert(kun26_lookup(doc,(const byte*)"/a\0",3,2,out,sizeof out,&total,&n)==0);
    assert(total==3 && !memcmp(out,"X\0Y",3));
    memset(out,0xaa,sizeof out);
    assert(kun26_lookup(doc,path,sizeof path-1,2,out,2,&total,&n)==-5);
    for (unsigned i=0;i<sizeof out;i++) assert(out[i]==0xaa);
    kun26_free(doc);
    static byte huge[65537];
    memset(huge,' ',sizeof huge);
    huge[0]='5';
    assert(kun26_select(huge,sizeof huge-1,NULL,0,3,NULL,0,&total,&n)==0 && n==5);
    assert(kun26_select(huge,sizeof huge,NULL,0,3,NULL,0,&total,&n)==-1);
    for (int depth=64;depth<=65;depth++) {
        memset(huge,'[',depth);
        huge[depth]='1';
        memset(huge+depth+1,']',depth);
        assert(kun26_select(huge,depth*2+1,NULL,0,0,NULL,0,&total,&n)==(depth==64?0:-1));
    }
}

static cell m[1048577],prev[1048577],v[3];
static cell string(const char *data) {
    unsigned header=(unsigned)m[2], p=header+5, n=(unsigned)strlen(data);
    m[header]=6+n;
    m[header+1]=1;
    m[p]=n;
    for (unsigned i=0;i<n;i++) m[p+1+i]=(unsigned char)data[i];
    unsigned bit=p-524288;
    m[55040+bit/64]|=UINT64_C(1)<<(bit%64);
    m[2]=m[40]=p+n+1;
    m[25]++; m[29]++; m[26]+=n+6; m[27]=m[26];
    return p;
}

static void reject(unsigned op) {
    cell saved[3];
    memcpy(saved,v,sizeof v);
    memcpy(prev,m,sizeof m);
    assert(!kun25_json(m,v,op));
    assert(!memcmp(saved,v,sizeof v) && !memcmp(prev,m,sizeof m));
}

int main(void) {
    project_tests();
    m[2]=m[40]=524289;
    m[0]=100128;
    m[1048576]=9001;
    cell src=string(record), path=string("/n/0");
    v[0]=src; v[1]=path;
    assert(kun25_json(m,v,41) && m[v[0]+1]==0 && m[v[0]+2]==(cell)INT64_MIN);
    assert(m[25]==4 && m[29]==4);
    v[0]=src; v[1]=string("/missing");
    reject(41);
    v[0]=src;
    assert(kun25_json(m,v,32));
    cell doc=m[v[0]+2];
    v[0]=doc; v[1]=0; v[2]=4;
    assert(kun25_json(m,v,37) && v[0]==6);
    v[0]=doc;
    assert(kun25_json(m,v,39) && m[v[0]]==1 && m[v[0]+1]=='n');
    v[0]=doc;
    assert(kun25_json(m,v,36));
    cell id=v[0];
    assert(id<m[doc+8]);
    v[0]=doc;v[1]=id;
    assert(kun25_json(m,v,38) && m[v[0]]==5);
    v[0]=doc;v[1]=0;v[2]=5;
    assert(kun25_json(m,v,36));
    v[1]=v[0];v[0]=doc;
    assert(kun25_json(m,v,40) && m[v[0]+1]==0 && m[v[0]-3]==6 && m[m[v[0]+2]]==3);
    v[0]=doc;v[1]=id;v[2]=3;
    m[m[doc+4]+id+2]=id;
    reject(36); reject(37);
    for (unsigned op=36;op<=41;op++) {v[0]=UINT64_MAX;reject(op);}
    assert(m[1048576]==9001);
    puts("PASS: JSON pointer validation and projection, Unicode, integer limits, owned indexes and KFC navigation guards.");
}
