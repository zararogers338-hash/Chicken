"""Compare tiled and untiled dynamic contractions to the VM, including aliases."""
from pathlib import Path
import json, os, re, subprocess as sp, tempfile

p=Path(__file__).resolve().parents[1]
env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
env.update(KUN_NATIVE_BACKEND='register')
def run(*cmd,data=b'',flags={}):
    x=sp.run(cmd,env=dict(env,**flags),cwd=d,capture_output=True,input=data,timeout=90)
    assert not x.returncode,(cmd,x.returncode,x.stdout[-320:],x.stderr[-620:])
    return x.stdout,x.stderr
head="""
fn compute(out: floats, a: floats, b: floats, rows: int, cols: int, depth: int) -> int {
    let i = 1
    let j = 19
    let k = 23
"""
tail="""
    return i*1000000+j*1000+k
}
fn main() {
    let rows=int(read())
    let cols=int(read())
    let depth=int(read())
    let share=int(read())
    let a=array(float,9901)
    let b=array(float,9901)
    let c=array(float,9901)
    let pos=0
    while pos < 9901 {
        a[pos]=float((pos*37+1)%127-63)/83.0
        b[pos]=float((pos*13+2)%137-68)/99.0
        c[pos]=float((pos*11+3)%139-69)/81.0
        pos=pos+1
    }
    if share==1 { c=a }
    if share==2 { c=b }
    if share==3 { a=b }
    if share==4 { a=b; c=b }
    let counters=compute(c,a,b,rows,cols,depth)
    println(counters)
    pos=0
    let hash=1469598103934665603u
    while pos<9901 {
        hash=hash*1099511628211u+float.bits(c[pos])
        hash=hash*1099511628211u+float.bits(a[pos])
        hash=hash*1099511628211u+float.bits(b[pos])
        pos=pos+1
    }
    println(hash)
}
"""
bodies=["""
    while i < rows {
        j=0
        while j < cols {
            out[i*cols+j]=out[i*cols+j]*1.125
            k=2
            while k < depth {
                out[i*cols+j]=out[i*cols+j]+(0.005*a[i*depth+k])*b[k*cols+j]
                k=k+1
            }
            out[i*cols+j]=out[i*cols+j]*0.75
            j=j+1
        }
        i=i+1
    }
""","""
    while i < rows {
        j=0
        while j < cols {
            out[i*cols+j]=out[i*cols+j]*1.125
            j=j+1
        }
        k=2
        while k < depth {
            j=0
            while j < cols {
                out[i*cols+j]=out[i*cols+j]+(0.005*a[i*depth+k])*b[k*cols+j]
                j=j+1
            }
            k=k+1
        }
        i=i+1
    }
"""]
packets=[(17,131,69,0),(16,65,33,0),(10,64,32,0),(0,128,34,0),(9,0,33,0),(10,65,0,0),(2,73,2,0)]
packets.extend((12,71,35,t) for t in range(1,5))
def expected(case,r,c,k):
    if r<=1:return 1000000+19000+23
    return r*1000000+c*1000+(23 if c==0 and not case else max(k,2))

with tempfile.TemporaryDirectory() as folder:
    d=Path(folder)
    env['KUN_CACHE_DIR']=str(d/'cache')
    for case,body in enumerate(bodies):
        source=d/f'schedule{case}.kun'
        source.write_text(head+body+tail)
        cvm=d/f'{case}.cvm'
        run(p/'bin/kun','bytecode',source,cvm)
        answers={}
        for t in packets:
            answer,err=run(p/'seed/egg-system',cvm,data=bytes(t))
            assert not err and int(answer.splitlines()[0])==expected(case,*t[:3])
            answers[t]=answer
        # Compare each code generation mode independently. The dispatcher
        # always chooses an ISA supported by both CPU and OS.
        for variant,flags in [
            ('auto',{}),('scalar',dict(KUN_B29_ISA='scalar')),
            ('avx2',dict(KUN_B29_ISA='avx2')),('untiled',dict(KUN_B29_TILING='off')),
            ('fallback',dict(KUN_B29_NUMERIC='off'))]:
            app=d/f'test-{case}-{variant}'
            flags.update(KUN_B29_EXPLAIN='1',KUN_B29_NUM_TRACE='1')
            _,log=run(p/'bin/kun','build','--b29','--opt-stats',source,app,flags=flags)
            stats=dict(re.findall(rb'(\w+)=(\d+)',log))
            active=variant not in ('fallback','untiled')
            assert bool(int(stats[b'tiled']))==active,log[-1200:]
            assert bool(int(stats[b'interchanged']))==(active and case==0),log[-1200:]
            if active:
                matches=[json.loads(line[len('B-29 NEST '):]) for line in log.decode().splitlines()
                        if line.startswith('B-29 NEST ')]
                pc=next(m['pc'] for m in matches if m.get('tiled') and m.get('depth')==3)
            for t in packets:
                result,trace=run(app,data=bytes(t))
                assert result==answers[t],(case,variant,t,result,answers[t])
                if active:
                    found=re.search(fr'B29 numeric pc={pc} isa=(\w+) status=(\w+)'.encode(),trace)
                    assert found,(case,t,trace[:300])
                    if variant=='scalar':assert found[1]==b'scalar'
                    if variant=='avx2':assert found[1] in (b'scalar',b'avx2')
                    if t[-1] in (1,2,4):assert found[2]==b'replay'
                    if t==(17,131,69,0):assert found[2]==b'commit'
                if variant=='fallback':assert not trace
    print('PASS: 110 native/VM schedule comparisons, dynamic shapes, ISA caps, untiled fallback, alias replay and counter exits.')
