#!/usr/bin/env python3
"""Differential checks of ephemeral JSON materialization and regex prefilter."""
from pathlib import Path
import ctypes as C, os, random, subprocess as sp, struct, tempfile
ROOT=Path(__file__).resolve().parents[1]
SEED=ROOT/'seed'
JSON=r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "kfc_heap.h"
extern int kun25_json(kfc_cell*,kfc_cell*,unsigned);
static kfc_cell m[KFC_VM_CELLS];
int main(int argc,char **argv) {
    assert(argc==2);
    const char *text="{\"numbers\":[1,2,3,4],\"nested\":{\"a\":false,\"u\":\"\\u9e21\"},\"long\":\"ABCDEFGHIJKLMNOPQRSTUVWXYZ123456789\"}";
    size_t n=strlen(text);
    m[0]=KFC_FIRST_FRAME; m[m[0]]=KFC_FRAME_BASE;
    m[KFC_FRONTIER]=KFC_FIRST_BLOCK;
    kfc_cell v[4]={n,KFC_SCALAR,0,0};
    unsigned flags=KFC_GEN_ALLOC|KFC_GEN_ADAPT|KFC_GEN_FEEDBACK|KFC_GEN_POLICY;
    assert(kun294_kfc(m,v,flags));
    unsigned src=v[0];
    for(unsigned i=0;i<n;i++)m[src+1+i]=(unsigned char)text[i];
    assert(kun25_json(m,v,32));
    unsigned doc=m[v[0]+2];
    assert(m[doc+8]==10 && m[doc+1]==src);
    unsigned names=m[doc+5],keys=m[doc+6];
    assert(names!=keys && m[names]==10 && m[keys]==10);
    unsigned shared=m[names+3]==m[names+4];
    assert(shared==(unsigned)(argv[1][0]=='1'));
    assert(kfc_live(m,m[names+3],KFC_SCALAR));
    /* Exact lookup of live fields still observes slot replacement. */
    unsigned before=m[KFC_BLOCKS];
    v[0]=doc; v[1]=0; v[2]=m[keys+2];
    assert(kun25_json(m,v,34) && v[0]==1);
    assert(m[KFC_BLOCKS]-before==1-shared);
    m[keys+2]=KFC_EMPTY_STRING;
    v[0]=doc; v[1]=0; v[2]=KFC_EMPTY_STRING;
    assert(kun25_json(m,v,34) && v[0]==1);
    /* A second parse must construct a different document and a fresh label. */
    v[0]=src;
    assert(kun25_json(m,v,32));
    unsigned second=m[v[0]+2];
    assert(second!=doc && m[second+5]!=names && m[m[second+5]+3]!=m[names+3]);
    assert(m[m[second+6]+2]!=KFC_EMPTY_STRING);
    printf("%llu %llu\n",(unsigned long long)m[KFC_CELLS],(unsigned long long)m[KFC_BLOCKS]);
}
'''
RX=r'''
#include "regex19.c"
/* Use the actual PCRE2 configuration and compare against its normal global
 * substitution count, including diagnostics, for the same pattern and data. */
long count_test(unsigned char *buf,size_t n,int fast,char *message) {
    if(!load_engine())return -999;
    filter18=fast;
    struct result r=kun_regex(46,0,buf,n);
    memcpy(message,error,strlen(error)+1);
    return r.value;
}
'''
KUN=r'''
import std.json
fn main(){
    let input="{ \"x\" : [ 1.0 , -0.0, 624.5 , true , null ], \"s\": \"\\\" 鸡 \\\\ \\uD83D\\uDC14 \" }"
    let i=0
    while i<300 {
        match json.parse(input) {
            Ok(doc) => {
                let x=json.get(doc,0,"x")
                if json.size(doc,x)!=5 {exit(70)}
                if i%100==0 {println(json.stringify(doc))}
            }
            Err(e) => {println(e);exit(71)}
        }
        i=i+1
    }
    match json.parse("{\"x\":1,\"x\":2}") {
        Ok(other) => exit(72)
        Err(bad) => println(bad)
    }
    kfc()
    //OBS
}
'''

def main(d):
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
    env.update(KUN_CACHE_DIR=str(d/'cache'),KUN_NATIVE_BACKEND='register')
    def run(*cmd,flags=None):
        r=sp.run(cmd,env={**env,**(flags or {})},capture_output=True,cwd=d,timeout=60)
        assert not r.returncode,(r.returncode,r.stderr[-640:],r.stdout[:100])
        return r.stdout,r.stderr
    cc=['cc','-std=c11','-O2','-Wall','-Werror','-I',SEED]
    (d/'check.c').write_text(JSON)
    run(*cc,'-DKUN_RUNTIME=1','check.c',SEED/'json24.c',SEED/'kfc_heap.c','-o','checker')
    counts=[]
    for fast in ('0','1'):
        out,_=run(d/'checker',fast,flags={'KUN_JSON_TRANSIENT':'on' if fast=='1' else 'off'})
        counts.append(tuple(map(int,out.split())))
    assert all(y<x for x,y in zip(*counts))
    print('PASS JSON live arrays, changed keys, document isolation, cells/blocks',counts)
    (d/'rx.c').write_text(RX)
    run(*cc,'-fPIC','-shared','rx.c','-o','rx.so','-ldl')
    lib=C.CDLL(str(d/'rx.so'))
    lib.count_test.restype=C.c_long
    lib.count_test.argtypes=[C.c_void_p,C.c_size_t,C.c_int,C.c_void_p]
    def result(p,s,fast):
        packet=struct.pack('<III',len(p),len(s),0)+p+s
        data=C.create_string_buffer(packet)
        error=C.create_string_buffer(384)
        return lib.count_test(data,len(packet),fast,error),error.value
    rng=random.Random(291804)
    choices=[b'aaaa',b'abcde|aaabb',b'[abd]Abcde|Aabc[ae]E',b'Q[XY]TT_*',
             b'abcd[12]|aaaab|b1234',b'abc|a',b'[ab]aZcda',b'[xy]Ab[Z]x[bc]TT',
             b'x'*32,b'x'*33,b'(?=.)',b'(',b'a|bc',b'',b'[123]xAAA',b'\\p{Han}+']
    for i in range(1600):
        n=rng.choice([127,128,129,143,144,145,159,160,161,512,1025,rng.randrange(128,3000)])
        p=rng.choice(choices)
        if i%3==0:
            w=rng.randrange(4,33)
            p=b'|'.join(b''.join(rng.choice([b'a',b'b',b'[ab]',b'x',b'c']) for _ in range(w))
                        for _ in range(rng.randrange(1,5)))
        s=rng.choice([b'a'*n,b'x'*n,(b'abcde\x00aabc1'*n)[:n],
                     bytes(rng.choice(b'aabcx') for _ in range(n))])
        if i%13==0:s+=b'\xff'
        elif i%7==0:s+='鸡🐤'.encode()
        assert result(p,s,True)==result(p,s,False),(i,p)
    for width in range(4,33):
        for residue in range(16):
            p=b'X'+b'0'*(width-2)+b'Z'
            s=b'Q'*(128+residue)+p+p
            assert result(p,s,True)==(2,b'')
    print('PASS 1,600 regex pairs and 464 final-position/tail checks')
    for observe in (False,True):
        source=KUN.replace('//OBS','println(blocks());println(peak());println(cycles());println(autos())' if observe else '')
        unit=d/'check.kun'
        unit.write_text(source)
        run(ROOT/'bin/kun','bytecode','--force',unit,d/'base.cvm')
        expected=run(ROOT/'seed/egg-system',d/'base.cvm')
        run(ROOT/'bin/kun','build','--force','--b29',unit,d/'native')
        for mode in ('off','on'):
            got=run(d/'native',flags={'KUN_JSON_TRANSIENT':mode})
            assert got==expected,(observe,mode,got,expected)
    print('PASS VM vs B-29, decimal tokens, escapes, duplicate keys and public heap observations')

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as folder:main(Path(folder))
