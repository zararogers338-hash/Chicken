#!/usr/bin/env python3
"""Compare nonblocking service paths and their fail-closed boundaries."""
import os,re,subprocess as sp,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
KUN=ROOT/'bin/kun'
CHECK=r'''
#include <assert.h>
#include <string.h>
#include "kfc_heap.h"
static kfc_cell m[KFC_VM_CELLS],snapshot[1048576];
static unsigned alloc(unsigned n){
    kfc_cell v[4]={n,KFC_SCALAR,0,0};
    assert(kun294_kfc(m,v,KFC_ALLOC));
    return v[0];
}
int main(void){
    m[0]=KFC_FIRST_FRAME;
    m[m[0]]=KFC_FRAME_BASE;
    m[KFC_FRONTIER]=m[KFC_HIGH]=KFC_FIRST_BLOCK;
    unsigned gap=alloc(1024);
    unsigned pin=alloc(kfc_limit(m)-m[KFC_FRONTIER]-KFC_HEADER_CELLS-1);
    m[pin+m[pin]]=311;
    m[pin-1]=1;
    kfc_cell dummy=0;
    assert(kun294_kfc(m,&dummy,KFC_SWEEP));
    assert(m[KFC_FREE]==1);
    struct kfc_arena a;
    assert(kfc_open(&a,m));
    memcpy(snapshot,m,sizeof snapshot);
    assert(!kfc_reserve_value(&a,1016,true));
    assert(!memcmp(snapshot,m,sizeof snapshot));
    m[KFC_STEP]=m[KFC_SINCE_GC]+1;
    assert(!kfc_reserve_value(&a,1015,true));
    m[KFC_STEP]=0;
    m[gap-1]=gap-5;
    assert(!kfc_reserve_value(&a,1015,true));
    m[gap-1]=0;
    assert(!memcmp(snapshot,m,sizeof snapshot));
    assert(kfc_open(&a,m)&&kfc_reserve_value(&a,1015,true));
    unsigned s=kfc_alloc(&a,1015,KFC_SCALAR,0);
    unsigned r=kfc_alloc(&a,3,KFC_RECORD,6);
    m[r+1]=m[r+3]=0;m[r+2]=s;
    kfc_publish(&a);
    assert(s==gap && r==s+1021 && r+3==pin-6);
    assert(kfc_live(m,s,KFC_SCALAR)&&kfc_live(m,r,KFC_RECORD));
    assert(!m[KFC_FREE] && m[KFC_BLOCKS]==3 && m[pin+m[pin]]==311);
    return 0;
}'''
OBS="""async fn main() {
    let i=0
    while i < 1100 {
        i=i+1
        yield
    }
    println(i)
    println(blocks())
    println(cycles())
    println(cells())
    println(autos())
    println(peak())
}
"""
RX=r'''import std.regex
import std.string
fn main() {
    println(string.from_int(-9223372036854775808))
    println(string.from_int(9223372036854775807i))
    let a=array(byte,8001)
    let i=0
    while i < len(a) {
        a[i]=byte(97+i%3)
        i=i+1
    }
    let s=freeze(a,len(a))
    match regex.count("a|bc",s) { Ok(x)=>println(x), Err(e)=>println(e) }
    match regex.count("(?=.)","猫\0🐓x") { Ok(x)=>println(x), Err(e)=>println(e) }
    match regex.replace_all("([abc])",s,"$1x") { Ok(x)=>println(len(x)), Err(e)=>println(e) }
    match regex.capture("([a-z]+)",s,1) { Ok(x)=>println(len(x)), Err(e)=>println(e) }
    match regex.count("(","invalid") { Ok(x)=>println(x), Err(e)=>println(e) }
}'''

def main(d):
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
    env.update(KUN_CACHE_DIR=str(d/'cache'),KUN_NATIVE_BACKEND='register')
    def run(*args,flags=None):
        p=sp.run(args,env={**env,**(flags or {})},capture_output=True,timeout=60,cwd=d)
        assert p.returncode==0,(args,p.returncode,p.stderr[-700:])
        return p.stdout,p.stderr
    (d/'check.c').write_text(CHECK)
    run('cc','-O2','-std=c11','-DKUN_RUNTIME=1','-I',ROOT/'seed',d/'check.c',ROOT/'seed/kfc_heap.c','-o',d/'probe')
    run(d/'probe')
    print('PASS exact-fit string + wrapper, corrupt span, one-cell shortage and budget refusal')
    for name,kind in [('async','scheduler_sites'),('async-network','scheduler_sites'),
                      ('http-loopback','http_sites'),('observer','scheduler_sites'),('regex','rx_values')]:
        src=ROOT/'examples'/(name+'.kun')
        if name in ('observer','regex'):
            src=d/(name+'.kun')
            src.write_text(OBS if name=='observer' else RX)
        cvm=d/'base.cvm'
        run(KUN,'bytecode','--force',src,cvm)
        expected=run(ROOT/'seed/egg-system',cvm,flags={'KUN_REGEX_WORKSPACE':'off'})
        for mode in ('off','on'):
            exe=d/'native'
            _,log=run(KUN,'build','--force','--b29','--opt-stats',src,exe,flags={'KUN_B29_SERVICES':mode})
            stats=dict(re.findall(rb'(\w+)=(\d+)',log))
            assert bool(int(stats[kind.encode()]))==(mode=='on' or kind=='rx_values'),(name,mode,log[-980:])
            actual=run(exe,flags={'KUN_KFC_REUSE':mode,'KUN_REGEX_WORKSPACE':mode})
            assert actual==expected,(name,actual,expected)
        print('PASS',name,'VM and both native configurations agree')
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as temp:main(Path(temp))
