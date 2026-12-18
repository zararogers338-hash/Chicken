"""P18. Genuine activation, hot faults, discarded temporaries, VM fallback."""
from pathlib import Path
import os, subprocess as sp, tempfile, re
p=Path(__file__).resolve().parents[1]
env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
def invoke(*args,**flags):
    v=sp.run(args,cwd=w,capture_output=True,env=dict(env,**flags),timeout=60)
    return v.returncode,v.stdout,v.stderr
def case(name,body,minimum=1,fault=False,**extra):
    f=w/'source.kun';f.write_text(body)
    rc,_,log=invoke(p/'bin/kun','bytecode','--force',f,'unit.cvm')
    assert rc==0,log[-550:]
    ref=invoke(p/'seed/egg-system','unit.cvm')
    assert ref[0]==(70 if fault else 0),(name,ref[0],ref[2][:160])
    for mode,trace in [('auto','1'),('auto','0'),('feedback','1'),('off','1')]:
        rc,_,log=invoke(p/'bin/kun','build','--b29','--opt-stats','--force',f,w/'demo',
                        KUN_B29_TIER=mode,KUN_TIER_TRACE=trace,**extra)
        assert rc==0,log[-500:]
        rc,out,msg=invoke(w/'demo')
        events=b''.join(l for l in msg.splitlines(True) if l.startswith(b'B29 IC '))
        rest=b''.join(l for l in msg.splitlines(True) if not l.startswith(b'B29 IC '))
        assert (rc,out,rest)==ref,(name,mode,rc,out[:60],rest[:160],ref[2][:160])
        hot=events.count(b'event=hot-hit ')
        if mode=='auto' and trace=='1':
            assert hot>=minimum,(name,hot,re.findall(rb'jit_\w+=\d+',log),events[:220])
        else:assert not hot and b'event=compile' not in events
    print('PASS',name,'4 VM comparisons')
with tempfile.TemporaryDirectory() as tmp:
    w=Path(tmp);env['KUN_CACHE_DIR']=str(w/'cache')
    sample=(p/'examples/jit2918.kun').read_text()
    case('AOT helper with two JIT methods',sample,2)
    case('direct JIT and methods',sample,3,KUN_B29_ACCESSORS='off')
    case('shared local and compare',"""interface Verify {fn ok(self,v:int)->bool}
struct Range {n:int}
impl Verify for Range {
 fn ok(self,v:int)->bool {let total=self.n+v;return total*total<total+12000}
}
fn main(){
 let a:Verify=new Range(13)
 let i=0
 while i<300 {if a.ok(i-30){println(i)};i=i+1;}
}""")
    case('binary64',"""interface Value {fn cost(self,v:float)->float}
struct Fee {p:float}
impl Value for Fee {
 fn cost(self,v:float)->float {let z=v+self.p;return (z*z)-(z+self.p)}
}
fn main(){
 let x:Value=new Fee(1.25)
 let i=0
 while i<300 {println(x.cost(float(i)));i=i+1;}
}""")
    for op in ['/','%']:
        case('hot arithmetic fault '+op,"""interface Price {fn calc(self,v:int)->int}
struct Pack {p:int}
impl Price for Pack {fn calc(self,v:int)->int {return self.p """+op+""" v}}
fn main(){
 let x:Price=new Pack(99)
 let i=0
 while i<300 {println(x.calc(190-i));i=i+1;}
}""",fault=True)
    case('checked wide',"""interface Total {fn cost(self,x:int)->int}
struct Fee {a:int}
impl Total for Fee {fn cost(self,x:int)->int {let z=x+self.a;return z*z+z}}
fn main(){
 let t:Total=new Fee(1)
 let i=0
 while i<200 {let x=i;if i==170 {x=4000000000};println(t.cost(x));i=i+1;}
}""",fault=True)
