"""Exercise tier transitions and compare observable behavior to CHV1."""
from pathlib import Path
import json,os,re,subprocess as sp,tempfile

ROOT=Path(__file__).resolve().parents[1]
ENV={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
KUN=ROOT/'bin/kun'
VM=ROOT/'seed/egg-system'
TIER=re.compile(rb'B29 tier [^\n]*\n')
def run(*args,packet=b'',**flags):
    x=sp.run(args,input=packet,cwd=d,capture_output=True,timeout=45,env=dict(ENV,**flags))
    return x.returncode,x.stdout,x.stderr
def check(name,source,packets,metric,*,error=False):
    path=d/(name+'.kun')
    path.write_text(source)
    cvm=d/(name+'.cvm')
    rc,_,diag=run(KUN,'bytecode',path,cvm)
    assert rc==0,(name,diag)
    expected={p:run(VM,cvm,packet=p) for p in packets}
    assert all(bool(x[0])==error for x in expected.values()),(name,expected)
    log=[]
    for isa in ('scalar','auto'):
        exe=d/(name+isa)
        rc,_,diag=run(KUN,'build','--b29','--opt-stats',path,exe,
                       KUN_B29_EXPLAIN='1',KUN_B29_ISA=isa)
        assert rc==0,(name,diag[-700:])
        plans=[json.loads(s[10:]) for s in diag.splitlines() if s.startswith(b'B-29 NEST {')]
        assert any(p.get(metric) for p in plans),(name,plans,diag[-380:])
        for packet,ref in expected.items():
            for mode in ('off','on'):
                rc,out,err=run(exe,packet=packet,KUN_B29_TIERS=mode,KUN_B29_TIER_TRACE='1')
                assert (rc,out,TIER.sub(b'',err))==ref,(name,packet,mode,isa,ref,err[-400:])
                marks=TIER.findall(err)
                if mode=='off':assert not marks
                elif isa=='auto':log+=marks
    print('PASS',name,len(packets),'packets across scalar/auto, feedback enabled/disabled',flush=True)
    return b''.join(log)

def main(body):return 'fn main(){\n'+body+'\n}\n'
with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp)
    ENV.update(KUN_CACHE_DIR=str(d/'cache'),KUN_NATIVE_BACKEND='register')
    feedback=check('feedback',"""
fn scale(a: floats,b: floats,n: int) {
    let i=0
    while i<n {
        b[i]=a[i]*1.5+1.0
        i=i+1
    }
}
fn main(){
    let a=array(float,16)
    let b=array(float,16)
    let i=0
    while i<15 {
        let target=b
        if int(read())==1 { target=a }
        scale(a,target,9)
        i=i+1
    }
    println(float.bits(a[2]))
    println(float.bits(b[2]))
}
""",[bytes([0]*5+[1]*6+[0]*4)],'tiered_regions')
    for reason in ('cold','warm','layout','backoff','retry'):
        assert ('reason='+reason).encode() in feedback,feedback
    assert b'result=replay' in feedback and b'result=commit' in feedback
    sample=check('transfer',main("""
        let n=int(read())
        let i=0
        let f=1.0
        while i<n {
            f=f+float(i)/13.0
            i=i+1
        }
        println(i)
        println(float.bits(f))
    """),[bytes([x]) for x in (1,31,32,33,73,200)],'tiered_regions')
    if b'tier=high' in feedback:assert b'reason=transfer' in sample
    check('late',main("""
        let n=int(read())
        let a=array(float,2)
        let i=0
        while i<n {
            a[0]=a[0]+1.0
            a[1]=1.0/float(i-65)
            i=i+1
        }
        println(i)
    """),[b'\x70'],'tiered_regions',error=True)
    check('twos',main("""
        let x=int(read())*1048576
        let c=1
        if int(read())>0 {x=0-x}
        while x%2==0 {
            c=c+1
            x=x/2
        }
        println(x)
        println(c)
    """),[bytes([x,b]) for x in (1,2,7,14,32) for b in (0,1)],'bit_scans')
    check('window',main("""
        let n=int(read())
        let a=array(int,n)
        let b=array(int,n)
        let i=0
        while i<n {a[i]=i*7; i=i+1}
        let pass=0
        let j=0
        let t=-1
        while pass<2 {
            i=0
            while i<n { b[i]=a[i]; i=i+1 }
            i=0
            j=n-1
            while i<j {
                t=b[i]
                b[i]=b[j]
                b[j]=t
                i=i+1
                j=j-1
            }
            pass=pass+1
        }
        println(i)
        println(j)
        println(t)
        i=0
        while i<n {println(b[i]); i=i+1}
    """),[bytes([n]) for n in (0,1,2,5,32,123)],'copy_windows')
    check('dispatch',main("""
        let i=0
        let v=int(read())
        let sum=0
        while i<75 {
            if v==2 { sum=sum+11 }
            else if v==3 { sum=sum-7 }
            else if v==4 { sum=sum*2 }
            else if v==6 { sum=sum+37 }
            else { sum=sum-3 }
            v=(v+1)%7
            i=i+1
        }
        println(sum)
    """),[bytes([n]) for n in range(8)],'fast_dispatches')
    recurrence="""
        let i=0
        let j=0
        let x=float(int(read()))
        let y=0.0
        while i<2 {
            j=0
            while j<32 && y<1.0 {
                x=x*x
                y=y+y
                j=j+1
            }
            i=i+1
        }
        println(float.bits(x))
    """
    check('finite',main(recurrence),[b'\0',b'\1'],'bursts')
    check('nonfinite',main(recurrence),[b'\2'],'bursts',error=True)
