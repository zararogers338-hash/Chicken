"""VM/CHN3 differential checks for guarded dispatch and adjacent prints."""
from pathlib import Path
import os, re, tempfile, subprocess as sp
ROOT=Path(__file__).resolve().parents[1]
KUN=ROOT/'bin/kun'
env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
def run(*args,data=b'',**flags):
    x=sp.run(args,cwd=d,input=data,capture_output=True,env=dict(env,**flags),timeout=50)
    return x.returncode,x.stdout,x.stderr
def compare(name,src,packets,want=(),failure=None):
    unit=d/(name+'.kun')
    unit.write_text(src)
    status,_,stderr=run(KUN,'bytecode','--force',unit,d/'ref')
    assert not status,(name,stderr[-600:])
    expected=[run(ROOT/'seed/egg-system',d/'ref',data=buf) for buf in packets]
    assert all((x[0]==70 and failure in x[2]) if failure else x[0]==0 for x in expected),(name,expected[0])
    for active,gc,checked in [(True,'auto',False),(True,'0',False),(False,'auto',False),(True,'1',True)]:
        extra=['--checked'] if checked else []
        rc,_,info=run(KUN,'build','--force','--b29','--opt-stats',*extra,unit,d/'app',
             KUN_KFC3=gc,KUN_B29_DISPATCH='on' if active else 'off',KUN_B29_PRINT='on' if active else 'off')
        assert rc==0,(name,info[-700:])
        stats={k:int(v) for k,v in re.findall(r'(\w+)=(\d+)',info.decode())}
        if not checked:
            for key in want:
                assert (stats[key]>0)==active,(name,key,active,stats[key])
        for i,packet in enumerate(packets):
            got=run(d/'app',data=packet)
            assert expected[i]==got,(name,active,gc,checked,expected[i][0],expected[i][1][:95],got[0],got[1][:95],got[2][:160])
    print('PASS',name,len(packets)*4,'native/VM checks')
    return len(packets)*4
body="""interface Rule { fn step(self,x:int)->int }
struct Add { a:int }
struct Mul { b:int }
struct Sub { c:int }
impl Rule for Add {fn step(self,x:int)->int {return x+self.a}}
impl Rule for Mul {fn step(self,x:int)->int {return x*self.b}}
impl Rule for Sub {fn step(self,x:int)->int {return x-self.c}}
fn select(n:int)->Rule{
    if n==0 {return new Add(8)}
    if n==1 {return new Mul(3)}
    return new Sub(6)
}
"""
state="""interface Step {fn inc(self,x:int)}
struct Red { v:int }
struct Blue { v:int }
struct Green { v:int }
impl Step for Red {fn inc(self,x:int){self.v=self.v+x}}
impl Step for Blue {fn inc(self,x:int){self.v=self.v+2*x}}
impl Step for Green {fn inc(self,x:int){self.v=self.v+3*x}}
fn main(){
 let a=new Red(0)
 let b=new Blue(0)
 let c=new Green(0)
 let value:Step=a
 let i=0
 let seed=int(read())
 while i<31 {
    if (seed+i)%3==0 {value=a}
    else if (seed+i)%3==1 {value=b}
    else {value=c}
    kfc()
    value.inc(i)
    i=i+1
 }
 println(a.v);println(b.v);println(c.v)
}"""
closures="""fn pick(n:int,t:int)->Fn<int,int>{
    if t==0 {return (x:int)=>n+x}
    if t==1 {return (x:int)=>n*x}
    return (x:int)=>x-n
}
fn main(){
 let seed=int(read())
 let i=0
 let y=0
 while i<37 {
    let f=pick(i,(i+seed)%3)
    kfc()
    y=y+f(i+1)
    i=i+1
 }
 println(y)
}"""
with tempfile.TemporaryDirectory() as td:
    d=Path(td)
    env.update(KUN_NATIVE_BACKEND='register',KUN_CACHE_DIR=str(d/'cc'))
    packets=[bytes([x]) for x in (0,1,2,3,7,12,32,127,255)]
    total=compare('multi',body+"""
fn main(){
 let seed=int(read())
 let f:Rule=select(seed%3)
 let i=0
 let sum=0
 while i<41 {
    if i%4==0 { f=select((i+seed)%3); kfc(); }
    sum=sum+f.step(i)
    i=i+1
 }
 println(sum)
}""",packets,['dispatch_arms','dispatch_tables'])
    total+=compare('closure',closures,packets,['dispatch_arms'])
    total+=compare('effect',state,packets,['dispatch_tables'])
    total+=compare('overflow',body+"""
fn main(){
    let a:Rule=select(0)
    print("before")
    println(a.step(9223372036854775807i))
}""",[b''],['dispatch_arms'],b'E0313')
    total+=compare('stdout',r'''fn main(){
 let i=int(read())
 print(i);print(" = ");print(i*100);print("\0鸡");println(i+2)
 println(-9223372036854775808i)
 println(18446744073709551615u)
 print(i);println(int(read()))
}''',[p+b'A' for p in packets],['print_groups'])
    total+=compare('prefix',r'''fn main(){
 let x=9223372036854775807i
 print(x);print(":");println(x+1)
}''',[b''],['print_groups'],b'E0313')
    total+=compare('observer',r'''fn main(){
 let n=int(read())
 print(n);print("x");println(n)
 println(cells());println(blocks())
}''',packets)
    print('PASS:',total,'alternate implementations, closure lifetimes, effects, integer faults, output and heap observations.')
