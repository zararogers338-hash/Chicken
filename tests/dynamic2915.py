"""Differential checks for dynamic numeric paths and guarded integer calls."""
import os,subprocess as sp,tempfile,json,re
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
KUN=ROOT/'bin/kun'
VM=ROOT/'seed/egg-system'
env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}

def run(*args,data=b'',**options):
    r=sp.run(args,cwd=work,env=dict(env,**options),input=data,capture_output=True,timeout=30)
    return r.returncode,r.stdout,r.stderr

def check(name,source,inputs,expect='',fault=False):
    src=work/(name+'.kun')
    cvm=work/(name+'.cvm')
    src.write_text(source)
    a,b,c=run(KUN,'bytecode',src,cvm)
    assert not a,(name,c)
    answers=[run(VM,cvm,data=d) for d in inputs]
    assert all(x[0]==(70 if fault else 0) for x in answers),(name,answers[:1])
    for mode in ('default','off','alloff'):
        app=work/(name+mode)
        a,b,c=run(KUN,'build','--b29','--opt-stats',src,app,KUN_B29_EXPLAIN='1',
                  KUN_B29_ACCESSORS=mode,KUN_B29_NUMERIC='off' if mode=='alloff' else 'on')
        assert not a,(name,c[-500:])
        plans=[json.loads(x[10:]) for x in c.splitlines() if x.startswith(b'B-29 NEST {')]
        if mode=='default' and expect:
            assert any(p.get(expect) for p in plans),(name,expect,plans,c[-600:])
        if mode!='default':assert not any(p.get('inlined_accessors') or p.get('accessor') for p in plans)
        for d,ref in zip(inputs,answers):
            got=run(app,data=d)
            assert ref==got,(name,mode,d,ref,got)
    print('PASS',name,len(inputs),'inputs x 3 native modes',flush=True)

helper="""
fn change(a: ints, i: int, k: int) -> int {
    if i < 0 || (k%3 == 1 && a[i] == 0) { return 0 }
    let old = a[i]
    a[i] = old+k
    a[i] = a[i]+1
    return old
}
"""
with tempfile.TemporaryDirectory() as tmp:
    work=Path(tmp)
    env.update(KUN_CACHE_DIR=tmp+'/cache',KUN_NATIVE_BACKEND='register')
    packets=[bytes([x]) for x in (0,1,2,7,17,29,131,255)]
    check('access',helper+"""
fn main() {
    let n=int(read())
    let a=array(int,23)
    let i=0
    let sum=change(a,-1,n)
    while i<n {
        change(a,i%23,i)
        sum=sum+change(a,(i*7)%23,n-i)
        i=i+1
    }
    println(sum)
    println(a[0])
    println(a[22])
}""",packets,'inlined_accessors')
    check('logic',"""
fn main(){
    let n=int(read())
    let a=array(int,n)
    let i=0
    let k=0
    while i<n {
        if (i%3==0 && a[i]==0) || (i>0 && a[i-1]>1) {
            a[i]=k+2
            k=k+1
        }
        i=i+1
    }
    println(k)
}""",packets,'short_circuits')
    check('bounds',"""
fn main(){
    let a=array(int,50)
    let i=0
    while i<50 {
        a[i]=i
        if i%2==0 { a[i]=i+1 }
        i=i+1
    }
    println(a[49])
}""",[b''],'elided_backups')
    check('journal',"""
fn put(a: ints, index: int) -> int {
    if a[0]!=0 { return 7 }
    a[0]=4
    a[0]=5
    return a[index]
}
fn main() {
    let a=array(int,8)
    println(put(a,int(read())))
}""",[b'\x08',b'\xff'],'accessor',True)
    check('alias',"""
fn add(a: ints,b: ints,k: int) -> int {
    if k<0 { return -1 }
    a[k]=b[k]+1
    b[k]=a[k]+2
    let result=b[k]
    return result
}
fn main(){
    let a=array(int,5)
    let b=array(int,5)
    if int(read())>10 { b=a }
    println(add(a,b,3))
    println(a[3])
}""",packets,'accessor')
    check('cast',"""
fn byte_at(a: bytes, n: int) -> int {
    if n<0 { return -1 }
    a[0]=byte(n)
    let result=int(a[0])
    return result
}
fn main(){
    let a=array(byte,1)
    let r=int(read())
    println(byte_at(a,256+r))
}""",packets,'accessor',True)
    check('dynamic_undo',"""
fn main(){
    let n=int(read())*32+1
    let a=array(int,n)
    let ids=array(int,3)
    ids[0]=0
    ids[1]=n-1
    ids[2]=n
    let i=0
    let x=0
    while i<3 {
        if a[0]>0 && i==0 { x=1/i }
        a[ids[i]]=5
        i=i+1
    }
    println(x)
}""",packets,'',True)
    check('effects',"""
fn log_value(x: int) -> int {
    println(x)
    return x+1
}
fn main(){
    let i=0
    while i<4 { i=log_value(i) }
    println(i)
}""",[b''])
