"""Reference bytecode, disabled numerical backend and P16 native paths."""
from pathlib import Path
import json,os,re,subprocess as sp,tempfile

ROOT=Path(__file__).resolve().parents[1]
KUN=ROOT/'bin/kun'
VM=ROOT/'seed/egg-system'
ENV={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
TRACE=re.compile(rb'B29 numeric pc=\d+ isa=\w+ status=(\w+)\n')

def run(*cmd,data=b'',**options):
    p=sp.run(cmd,cwd=work,env=dict(ENV,**options),input=data,capture_output=True,timeout=45)
    return p.returncode,p.stdout,p.stderr

def check(name,source,values,metric,*,force_small=False,fail=False,repeat=False):
    src=work/(name+'.kun')
    cvm=work/(name+'.cvm')
    src.write_text(source)
    code,_,err=run(KUN,'bytecode',src,cvm)
    assert code==0,(name,err[-800:])
    expected={n:run(VM,cvm,data=bytes([n])) for n in values}
    for n,(code,out,err) in expected.items():
        assert bool(code)==fail,(name,n,code,err[-300:])
    for mode in ('off','scalar','auto'):
        exe=work/(name+mode)
        options={'KUN_B29_NUMERIC':'off'} if mode=='off' else {'KUN_B29_ISA':mode}
        code,_,err=run(KUN,'build','--b29','--opt-stats',src,exe,
                     KUN_B29_NUM_TRACE='1',KUN_B29_EXPLAIN='1',**options)
        assert code==0,(name,err[-800:])
        plans=[json.loads(l[10:]) for l in err.splitlines() if l.startswith(b'B-29 NEST {')]
        if mode!='off':
            assert any(p.get(metric) for p in plans),(name,metric,plans,err[-500:])
        for n,answer in expected.items():
            ret,out,err=run(exe,data=bytes([n]))
            marks=TRACE.findall(err)
            assert (ret,out,TRACE.sub(b'',err))==answer,(name,n,mode,ret,out,err[-200:],answer)
            if mode=='off':assert not marks
            elif repeat:
                assert marks.count(b'commit')>=3,(name,marks)
                if fail:assert marks.count(b'replay')==1,(name,marks)
            elif force_small:
                assert b'commit' in marks
                ret,out,err=run(exe,data=bytes([n]),KUN_B29_FIXED_UNDO='1')
                assert (ret,out,TRACE.sub(b'',err))==answer
                assert TRACE.findall(err)==[b'replay'],(name,err)
    print('PASS',name,len(values),'inputs',flush=True)

def main(body):
    return 'fn main() {\n'+body+'\n}\n'

with tempfile.TemporaryDirectory() as d:
    work=Path(d)
    ENV.update(KUN_NATIVE_BACKEND='register',KUN_CACHE_DIR=str(work/'cache'))
    check('ordered',main("""
        let a=array(float,257)
        let n=int(read())
        let i=0
        while i<n {
            a[i]=float(i%7-3)
            i=i+1
        }
        let sum=0.0
        i=0
        while i<n {
            sum=sum+a[i]*(1.0/float((i+3)*(i+4)/2+1))
            i=i+1
        }
        println(float.bits(sum))
        println(i)"""),[0,1,15,31,32,33,63,64,95,127,254],'ordered_reductions')
    check('overflow',main("""
        let a=array(float,80)
        let i=0
        let v=1000000000.0
        while i<21 { v=v*1000000000.0; i=i+1 }
        a[int(read())]=v
        i=0
        let s=0.0
        while i<80 {
            s=s+(a[i]*v)/float(i+1)
            i=i+1
        }
        println(s)"""),[0,31,32,79],'ordered_reductions',fail=True)
    check('workspace',main("""
        let n=3000+int(read())
        let a=array(float,n)
        let i=0
        while i<n {
            a[i]=float(i)*0.125+0.75
            i=i+1
        }
        println(float.bits(a[n-1]))"""),[0,33,255],'workspace_regions',force_small=True)
    check('stride',main("""
        let a=array(int,35)
        let i=0
        let j=0
        let s=0
        while i<35 {
            j=i+7
            while j<35 {
                a[j+6]=a[j+6]+i+1
                j=j+7
            }
            i=i+7
        }
        i=34
        while i>=0 {
            s=s+a[i]
            i=i-7
        }
        println(s)
        println(i)"""),[1],'strided_loops')
    check('helper',"""
fn shrink(x: float) -> float {
    if x<0.0 { exit(74) }
    if x==0.0 { return 0.0 }
    let y=x
    while y>=2.0 { y=y*0.5 }
    return y
}
fn main() {
    let i=0
    let x=0.0
    let n=int(read())
    while i<n {
        x=x+shrink(float(i))
        i=i+1
    }
    println(float.bits(x))
}""",[0,9,128,255],'inlined_accessors')
    # After any committed output the replay must start at that iteration,
    # not at the beginning of the loop. The first failure still wins.
    for fault in (False,True):
        check('drain'+str(int(fault)),"""
fn emit(a: ints, pos: int) {
    println(a[pos-1])
}
fn main(){
    let a=array(int,7)
    let j=0
    let i=0
    let n=int(read())
    while i<n {
        a[j]=i*3
        """+('a[j]=a[j]+1/(i-23)' if fault else '')+"""
        i=i+1
        j=j+1
        if j==7 { emit(a,j); j=0 }
    }
    println(j)
}""",[28,37,241],'effect_exits',repeat=True,fail=fault)
    check('side_guard',"""
fn bump(a: ints,x: int) -> int {
    if a[0]!=0 { return 0 }
    a[0]=1
    if x==7 { exit(78) }
    return x
}
fn main(){
    let a=array(int,2)
    println(bump(a,int(read())))
}""",[7],'accessor',fail=True)
