"""Native fast path, exception diagnostics, slow replay and optional AOT guards."""
from pathlib import Path
import os, re, subprocess as sp, tempfile
root=Path(__file__).resolve().parents[1]
kun=root/'bin/kun'
env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
def run(*cmd,data=b'',ok=True,**flags):
    r=sp.run(cmd,cwd=d,env=dict(env,**flags),input=data,capture_output=True,timeout=20)
    if ok:assert r.returncode==0,(cmd,r.returncode,r.stderr[-580:])
    return r.returncode,r.stdout,r.stderr

# Keep the access valid until after writes have occurred. Without undo the
# replay will cross the integer limit at the wrong operation or FP fault.
cases={
    'late':('let n=int(read())*1000','a[0]=a[0]/float(n-i-1)',bytes([100]),70),
    'huge':('let n=int(read())*1000000000*100','a[0]=a[0]/a[1]',bytes([1]),70),
    'overflow':('let n=90','a[0]=a[0]*1000000000.0',b'',70),
    'checked':('let n=7\n let z=2147483648*4294967295+2147483640','a[0]=a[0]+float(i)\n z=z+i',b'',70),
    'indirect':('let n=10\n let x=array(int,10)\n x[6]=13','a[x[i]]=a[0]+0.5',b'',70),
    'direct':('let n=12','a[i]=a[0]+0.5',b'',70),
    'negative':('let n=2','a[i-1]=a[0]+0.5',b'',70),
    'fraction':('let n=9','a[i]=a[0]+float(i)/3.0',b'',0),
    'rollback':('let n=9\n let x=array(int,10)\n x[6]=30',
                'a[0]=a[0]+1.0\n if a[0] > 10.0 { a[0]=1.0/a[1] }\n a[x[i]]=a[0]',b'',70),
}
with tempfile.TemporaryDirectory() as td:
    d=Path(td)
    env.update(KUN_CACHE_DIR=str(d/'cache'),KUN_NATIVE_BACKEND='register')
    for name,(setup,body,data,rc) in cases.items():
        src=d/(name+'.kun')
        src.write_text('fn main() {\n let a=array(float,10)\n a[0]=1.0\n let i=0\n '+setup+
            '\n while i < n {\n '+body+'\n i=i+1\n }\n println(i)\n println(float.bits(a[8]))\n}\n')
        run(kun,'bytecode',src,d/(name+'.cvm'))
        oracle=run(root/'seed/egg-system',d/(name+'.cvm'),data=data,ok=False)
        assert oracle[0]==rc,(name,oracle)
        for mode in ('0','auto'):
            _,_,log=run(kun,'build','--b29','--force','--opt-stats',src,d/'app',KUN_KFC3=mode,
                        KUN_B29_NUM_TRACE='1')
            assert b'num_regions=1 ' in log,(name,log[-980:])
            code,out,err=run(d/'app',data=data,ok=False)
            marks=re.findall(rb'B29 numeric pc=\d+ isa=\w+ status=(\w+)\n',err)
            err=re.sub(rb'B29 numeric [^\n]+\n',b'',err)
            assert (code,out,err)==oracle,(name,mode,oracle,code,out,err[:260])
            assert marks==([b'replay'] if rc else [b'commit']),(name,mode,marks[:10])
    print('PASS: 18 KFC2/auto numeric VM comparisons, exact first error, bounds, checked overflow, FP faults, undo and one-shot replay.')
    src=d/'fission.kun'
    for dependent in (False,True):
        # If the pointwise update reads the running total or vice versa,
        # splitting these stores changes the result.
        src.write_text("""fn main() {
    let rows=int(read())
    let cols=int(read())
    let a=array(float,18)
    let b=array(float,25)
    let i=0
    let j=0
    while i<rows {
        j=i+1
        while j<cols {
            b[j]=b[j]+WEIGHT*float(i+j)
            a[i]=a[i]+float(j)*0.25
            j=j+1
        }
        i=i+1
    }
    println(j)
    i=0
    while i<18 {
        println(float.bits(a[i]))
        i=i+1
    }
    j=0
    while j<25 {
        println(float.bits(b[j]))
        j=j+1
    }
}""".replace('WEIGHT','a[i]' if dependent else '2.5'))
        cvm=d/('sum'+str(int(dependent))+'.cvm')
        run(kun,'bytecode',src,cvm)
        _,_,log=run(kun,'build','--b29','--force','--opt-stats',src,d/'app')
        assert b'pinned_fp=1 ' in log and (b'fission=1 ' in log)==(not dependent),log[-750:]
        for rows,cols in ((0,0),(0,25),(12,0),(1,2),(14,11),(18,25),(7,26),(19,25)):
            data=bytes([rows,cols])
            assert run(d/'app',data=data,ok=False)==run(root/'seed/egg-system',cvm,data=data,ok=False)
    print('PASS: 16 triangular live-outs and complete arrays, independent fission, cross-dependence rejection and out-of-range errors.')
    src=root/'benchmarks/preview13/small/ports/gemm.kun'
    _,_,log=run(kun,'build','--b29','--force','--opt-stats',src,d/'app')
    stats={k:int(v) for k,v in re.findall(rb'(\w+)=(\d+)',log)}
    assert all(stats[k]>0 for k in (b'ymm_fp',b'zmm_fp',b'nest_phi',b'range_hoists',b'tiled')),log[-1100:]
    assert stats[b'nest_depth']==3 and stats[b'num_versions']==3 and stats[b'checked_indices']==0
    data=bytes([1,2,3,255])
    baseline=run(d/'app',data=data)
    (d/'gcc').write_text('#!/bin/sh\nexit 1\n')
    (d/'gcc').chmod(0o755)
    _,_,log=run(kun,'build','--b29','--force','--opt-stats',src,d/'app',PATH=str(d)+':'+env['PATH'])
    assert b'num_regions=0 ' in log and run(d/'app',data=data)==baseline
    print('PASS: packed YMM/ZMM arithmetic, range hoisting, loop SSA, and compiler failure fallback.')
