"""Compare per-shape feedback and write-log transitions to the bytecode VM."""
from pathlib import Path
import json, os, re, subprocess as sp, tempfile

ROOT=Path(__file__).resolve().parents[1]
BASE={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
TRACE=re.compile(rb'B29 tier [^\n]*\n')
def run(*args,packet=b'',**opts):
    r=sp.run(args,input=packet,capture_output=True,timeout=45,cwd=wd,env=dict(BASE,**opts))
    return r.returncode,r.stdout,r.stderr

def compare(name,source,packet,metric,error=False):
    src=wd/(name+'.kun')
    cvm=wd/(name+'.cvm')
    src.write_text(source)
    kun=ROOT/'bin/kun'
    code,_,err=run(kun,'bytecode',src,cvm)
    assert code==0,(name,err[-700:])
    ref=run(ROOT/'seed/egg-system',cvm,packet=packet)
    assert bool(ref[0])==error,(name,ref)
    records=[]
    for variant in ('auto','scalar','off'):
        app=wd/(name+variant)
        flags={'KUN_B29_LOGS':'off'} if variant=='off' else {'KUN_B29_ISA':variant}
        rc,out,log=run(kun,'build','--b29','--opt-stats',src,app,
                       KUN_B29_EXPLAIN='1',**flags)
        plans=[json.loads(l[10:]) for l in log.splitlines() if l.startswith(b'B-29 NEST {')]
        assert rc==0 and plans,(name,log[-850:])
        if variant!='off':assert any(p.get(metric) for p in plans),(name,plans)
        else:assert not any(p.get('adaptive_logs') for p in plans)
        for mode in ('on','off'):
            rc,out,err=run(app,packet=packet,KUN_B29_TIERS=mode,KUN_B29_TIER_TRACE='1')
            assert (rc,out,TRACE.sub(b'',err))==ref,(name,variant,mode,ref,out,err[-700:])
            if variant=='auto' and mode=='on':records=TRACE.findall(err)
    print('PASS',name,flush=True)
    return records

writes="""
fn scatter(a: ints,n: int) -> int {
    let i=0
    let k=0
    while i<n {
        k=i%67
        a[k]=a[k]+1
        i=i+1+k%1
    }
    return a[0]
}
fn main() {
    let a=array(int,2049)
    let i=0
    while i<7 {
        let n=int(read())*100
        println(scatter(a,n))
        i=i+1
    }
}
"""
shapes="""
fn update(a: floats,b: floats,k: int) {
    let i=0
    while i<k {
        b[i]=a[i]*1.25+1.0
        i=i+1
    }
}
fn main() {
    let a=array(float,32)
    let b=array(float,32)
    let c=array(float,16)
    let x=b
    let i=0
    while i<18 {
        let tag=int(read())
        x=b
        if tag==1 { x=a }
        if tag==2 { x=c }
        update(a,x,8)
        println(float.bits(x[7]))
        i=i+1
    }
}
"""
late="""
fn main(){
    let a=array(int,4097)
    let i=0
    let z=1
    let n=int(read())*100
    while i<n {
        let k=(i*4093)%4097
        if i>600 && a[k]>0 { z=z/(i-i) }
        a[k]=a[k]+1
        if i==850 { a[k+5000]=1 }
        i=i+1+k%1
    }
    println(z)
}
"""
with tempfile.TemporaryDirectory() as temp:
    wd=Path(temp)
    BASE.update(KUN_CACHE_DIR=temp+'/cache',KUN_NATIVE_BACKEND='register')
    rows=compare('writes',writes,bytes([1,10,9,9,9,1,1]),'adaptive_logs')
    assert any(b'log=sample' in x for x in rows),rows
    assert any(b'log=dense' in x for x in rows),rows
    assert any(b'log=reuse' in x for x in rows),rows
    rows=compare('shapes',shapes,bytes([0,1,2]*6),'layout_sites')
    assert any(b'shapes=3' in x and b'local=6' in x for x in rows),rows
    assert any(b'reason=backoff' in x for x in rows),rows
    assert any(b'heat=3' in x and b'reason=layout' in x for x in rows),rows
    rows=compare('late',late,b'\x0a','adaptive_logs',True)
    assert any(b'result=replay' in x for x in rows),rows
