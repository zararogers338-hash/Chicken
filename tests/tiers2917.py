"""Exercise cold, mono, polymorphic, compiled and megamorphic execution."""
from pathlib import Path
import os,re,subprocess as sp,tempfile
p=Path(__file__).resolve().parents[1]
env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
def run(*cmd,packet=b'',**options):
    x=sp.run(cmd,cwd=d,input=packet,env=dict(env,**options),capture_output=True,timeout=65)
    return x.returncode,x.stdout,x.stderr
def test(name,s,packets,events=True,err=False):
    path=d/(name+'.kun');path.write_text(s)
    status,_,diag=run(p/'bin/kun','bytecode','--force',path,'a.cvm')
    assert not status,diag[-700:]
    answers=[run(p/'seed/egg-system','a.cvm',packet=q) for q in packets]
    for rc,out,diag in answers:
        if err:assert rc==70 and b'E0313' in diag and out==b'prefix\n',(rc,out,diag)
        else:assert rc==0 and not diag,(rc,out,diag)
        if name=='fifth':assert out==b'195100\n'
    for tier,trace in [('auto',True),('feedback',True),('off',True),('auto',False)]:
        rc,_,log=run(p/'bin/kun','build','--b29','--opt-stats','--force',path,'demo',
                     KUN_B29_TIER=tier,KUN_TIER_TRACE=str(int(trace)))
        assert not rc,log[-680:]
        if events:
            stats=dict(re.findall(rb'(\w+)=(\d+)',log))
            assert bool(int(stats[b'ic_sites']))==(tier!='off')
            assert bool(int(stats[b'jit_candidates']))==(tier=='auto')
        for feed,expected in zip(packets,answers):
            rc,out,stderr=run(d/'demo',packet=feed)
            msgs=re.findall(rb'(?m)^B29 IC pc=\d+ event=[^\n]+\n',stderr)
            rest=re.sub(rb'(?m)^B29 IC pc=\d+ event=[^\n]+\n',b'',stderr)
            assert (rc,out,rest)==expected,(name,tier,rc,out[:120],rest[:210],expected)
            lines=b''.join(msgs)
            if not trace or tier=='off':assert not lines
            elif events:
                assert b'event=monomorphic' in lines,lines[:240]
                if tier=='feedback':
                    assert b'event=compile' not in lines and b'event=baseline' in lines
                else:
                    assert b'event=compile' in lines and b'event=hot-hit' in lines,lines
                    if name=='fifth':
                        assert lines.count(b'event=compile')==4 and lines.count(b'event=megamorphic')==1
                        assert b'types=5' in lines and b'hits=32' in lines
                    if name=='separate':
                        assert len(set(re.findall(rb'pc=(\d+) event=compile',lines)))==2,lines
    print('PASS',name,len(packets)*4,'feedback and VM comparisons')
prefix="""interface Transform {fn apply(self,x:int)->int}
struct Plus {n:int}
impl Transform for Plus {fn apply(self,x:int)->int {return self.n+x}}
"""
with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp);env.update(KUN_CACHE_DIR=str(d/'cache'),KUN_NATIVE_BACKEND='register')
    test('fifth',(p/'examples/feedback2917.kun').read_text(),[b''])
    test('separate',prefix+"""
fn main(){
 let a=new Plus(1)
 let b=new Plus(2)
 let x:Transform=a
 let y:Transform=b
 let sum=0
 let i=0
 while i<200 {
     if i==97 {a.n=3;kfc();}
     if i==112 {y=new Plus(5);kfc();}
     sum=sum+x.apply(i)+y.apply(i)
     i=i+1
 }
 println(sum)
}""",[b''])
    test('replay',prefix+"""
fn main(){
 let a:Transform=new Plus(3)
 let i=0
 let x=2
 while i<111 {
    if i==110 {println("prefix"); x=9223372036854775807i;}
    x=a.apply(x)
    i=i+1
 }
}""",[b''],err=True)
    test('lambdas',"""fn plus(k:int)->Fn<int,int> {return (x:int)=>k+x*2}
fn main(){
 let base=int(read())
 let f=plus(base)
 let i=0
 let a=0
 while i<221 {
    if i%40==0 { f=plus(i+base);kfc(); }
    a=a+f(i)
    i=i+1
 }
 println(a)
}""",[bytes([v]) for v in (0,1,127,255)])
    test('side',"""interface Op { fn call(self,x:int) }
struct Row { n:int }
impl Op for Row { fn call(self,x:int) {self.n=self.n+x} }
fn main(){
 let v=new Row(0)
 let r:Op=v
 let i=0
 while i<300 {r.call(i);i=i+1;}
 println(v.n)
}""",[b''],events=False)
    runcc=sp.run(['cc','-O2','-Wall','-Wextra','-Werror','-std=c11',p/'tests/tier2917.c','-o',d/'unit'],
                 cwd=d,capture_output=True)
    assert not runcc.returncode,runcc.stderr[:600]
    sp.run([d/'unit'],cwd=d,check=True)
    print('PASS: 32 VM/native comparisons including mutation, GC, hot faults, cache saturation and build modes.')
