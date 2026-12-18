"""Check P14 structured scalar loops against the VM and the disabled path."""
from pathlib import Path
import json
import os
import re
import subprocess as sp
import tempfile

ROOT=Path(__file__).resolve().parents[1]
KUN=ROOT/'bin/kun'
VM=ROOT/'seed/egg-system'
ENV={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
TRACE=re.compile(rb'B29 numeric pc=\d+ isa=\w+ status=(\w+)\n')

def run(*argv, data=b'', **options):
    return sp.run(argv,cwd=work,input=data,capture_output=True,timeout=35,
                  env=dict(ENV,**options))

def main(body):
    return 'fn main() {\n'+body+'\n}\n'

def check(name,source,inputs=(b'',),*,metrics=(),fault=False,commit=True):
    src=work/(name+'.kun')
    src.write_text(source)
    cvm=work/(name+'.cvm')
    p=run(KUN,'bytecode',src,cvm)
    assert p.returncode==0,(name,p.stderr)
    expected=[]
    for data in inputs:
        ref=run(VM,cvm,data=data)
        assert ref.returncode==(70 if fault else 0),(name,ref.stderr,data)
        expected.append((ref.returncode,ref.stdout,ref.stderr))
    for mode in ('on','off'):
        app=work/(name+'-'+mode)
        built=run(KUN,'build','--b29','--opt-stats',src,app,
                  KUN_B29_NUMERIC=mode,KUN_B29_EXPLAIN='1',KUN_B29_NUM_TRACE='1')
        assert built.returncode==0,(name,built.stderr[-800:])
        plans=[json.loads(l[10:]) for l in built.stderr.splitlines() if l.startswith(b'B-29 NEST {')]
        count=int(re.search(rb'num_regions=(\d+)',built.stderr)[1])
        if mode=='on':
            assert count>0,(name,plans,built.stderr[-600:])
            for metric in metrics:
                assert any(p.get(metric) for p in plans),(name,metric,plans)
        else:
            assert count==0,name
        observed=[]
        for data,oracle in zip(inputs,expected):
            actual=run(app,data=data)
            marks=TRACE.findall(actual.stderr)
            observed+=marks
            output=(actual.returncode,actual.stdout,TRACE.sub(b'',actual.stderr))
            assert output==oracle,(name,data,mode,output,oracle)
            if mode=='off':assert not marks
            elif fault:assert marks.count(b'replay')==1,(name,marks)
        if mode=='on' and commit and not fault:
            assert b'commit' in observed,(name,observed)
    print('PASS',name,len(inputs),'VM comparisons per mode',flush=True)

with tempfile.TemporaryDirectory() as td:
    work=Path(td)
    ENV.update(KUN_CACHE_DIR=str(work/'cache'),KUN_NATIVE_BACKEND='register')
    packets=[bytes([n]) for n in (0,1,2,3,19,71,127,254)]
    check('scalar',main("""
    let n=int(read())*13
    let i=0
    let sum=0.0
    let s=1.0
    while i<n {
        sum=sum+s/float(i*3+1)
        s=0.0-s
        i=i+1
    }
    println(float.bits(sum))
    println(i)"""),packets,metrics=('scalar_regions','fp_ops'))
    check('strides',main("""
    let n=int(read())
    let a=array(int,260)
    let i=0
    let j=0
    let total=0
    while i<n {
        j=i
        while j>=0 {
            a[j]=a[j]+i
            total=total+a[j]
            j=j-3
        }
        i=i+5
    }
    println(total)
    println(i)
    println(j)"""),packets,metrics=('strided_loops',))
    check('dynamic',main("""
    let n=int(read())
    let step=n%7+1
    let i=0
    let s=0.0
    while i<n && 1.0/float(n-i)>0.0 {
        s=s+float(i)
        i=i+step
    }
    println(float.bits(s))
    println(i)"""),packets,metrics=('dynamic_loops','short_circuits'))
    check('unsigned',main("""
    let u=18446744073709551615u
    let i=0
    let a=0u
    while i<64 {
        a=a*131u+u%32u
        u=u/2u
        i=i+1
    }
    println(a)
    println(u)"""),metrics=('bit_ops',))
    check('signed',main("""
    let x=-2147483648*2147483648*2
    let i=0
    let s=0
    while i<60 {
        s=s+x%256
        x=x/2+3
        i=i+1
    }
    println(x)
    println(s)"""),metrics=('bit_ops',))
    check('exit',"""
fn scan(n: int, a: ints) -> int {
    let i=0
    let t=0.0
    while i<20 {
        if t>float(n) { return i }
        a[i]=i+9
        t=t+float(i)
        i=i+1
    }
    return i
}
fn main() {
    let a=array(int,20)
    let stop=scan(int(read()),a)
    println(stop)
    println(a[stop-1])
    println(a[19])
}""",packets,metrics=('resumes',))
    check('casts',main("""
    let n=int(read())
    let i=0
    let x=0u
    let s=0
    while i<n {
        x=uint(float(i)*20.75)
        s=s+int(float(x))+int(byte(i))
        i=i+1
    }
    println(s)"""),packets)
    # If any chunk is not restored, the original replay would fail first
    # at a different source location (division instead of array bounds).
    check('undo',main("""
    let a=array(float,4110)
    let items=array(int,8)
    items[0]=0
    items[1]=32
    items[2]=2048
    items[3]=4109
    items[4]=32
    items[5]=0
    items[6]=4109
    items[7]=4110
    let i=0
    let zero=0.0
    while i<8 {
        let k=items[i]
        if i==0 && a[0]+a[32]+a[2048]+a[4109]>0.0 {
            zero=1.0/zero
        }
        a[k]=a[k]+1.0
        i=i+1
    }
    println(i)"""),fault=True)
    for label,stmt in [('fpzero','f=f/float(i)'),('nonfinite','f=f*f'),
                       ('add','i=i+2147483648*4294967295+2147483647'),
                       ('division','i=q/d'),('remainder','i=q%d'),
                       ('float_to_uint','i=int(uint(0.0-f))'),
                       ('float_to_int','i=int(f*f*f)'),
                       ('byte_range','i=int(byte(i+256))')]:
        check(label,main("""
        let i=0
        let f=1000000000.0
        let q=-2147483648*2147483648*2
        let d=-1
        let n=int(read())*1000000000*100
        while i<n {
            """+stmt+"""
            f=f+0.25
            i=i+1
        }
        println(i)"""),[b'\x01'],fault=True)
