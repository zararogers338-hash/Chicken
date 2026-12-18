"""Differential and path checks for private object graphs and lean call entries."""
from pathlib import Path
import os
import re
import tempfile
import subprocess as sp

ROOT=Path(__file__).resolve().parents[1]
KUN=ROOT/'bin/kun'
VM=ROOT/'seed/egg-system'


def invoke(*cmd, data=b'', ok=True, **opts):
    p=sp.run(cmd, cwd=work, input=data, capture_output=True, timeout=120,
             env=dict(env,**opts))
    if ok and p.returncode:
        raise AssertionError((cmd,p.returncode,p.stderr[-800:]))
    return p.returncode,p.stdout,p.stderr


def compare(name,source,expected,*,data=b'',scoped=False,lean=False,error=None):
    f=work/(name+'.kun')
    f.write_text(source)
    ref=work/(name+'.cvm')
    invoke(KUN,'bytecode',f,ref)
    baseline=invoke(VM,ref,data=data,ok=False)
    if expected is not None:
        assert baseline[1]==expected,(name,baseline)
    if error:
        assert baseline[0]==70 and error in baseline[2],baseline
    else:
        assert baseline[0]==0 and not baseline[2],baseline
    for mode in ['off','on']:
        elf=work/(name+'.'+mode)
        _,_,report=invoke(KUN,'build','--opt-stats','--b29',f,elf,
                          KUN_SCOPED_RECORDS=mode,KUN_LEAN_CHAINS=mode,
                          KUN_HOT_TRACE='1')
        rc,out,err=invoke(elf,data=data,ok=False)
        events=re.findall(rb'B29 hot (\w+)(?: \d+)?\n',err)
        clean=re.sub(rb'B29 hot \w+(?: \d+)?\n',b'',err)
        assert (rc,out,clean)==baseline,(name,mode,baseline,(rc,out,clean))
        assert (b'scope' in events)==(scoped and mode=='on'),(name,events[-12:],report[-600:])
        if lean and mode=='on':
            assert b'undo' in events and (b'suffix' in events or b'chain' in events),events
        if mode=='off':
            assert not re.search(rb'(?:scoped_record_sites|lean_chain_sites)=[1-9]',report)
    print('PASS',name,flush=True)


BASE='''
struct atom{x:int, y:int}
struct row{first:atom,second:atom,extra:int}
struct top{a:row,b:row}
fn item()->atom{return new atom(11,17)}
fn small()->row{return new row(item(),item(),4)}
fn make()->top{return new top(small(),small())}
fn pair(v:atom)->int{return v.y-v.x}
fn sum(r:row)->int{return pair(r.second)+r.extra*pair(r.first)}
fn fold(t:top)->int{return sum(t.b)-1+sum(t.a)}
'''
RUN='''
fn main(){
    let retained=make()
    retained.a.first.y=100
    let i=0
    let total=0
    while i<intval {
        total=total+fold(make())
        i=i+1
    }
    let zeros=array(int,80)
    i=0
    while i<80 {
        if zeros[i]!=0 {exit(53)}
        i=i+1
    }
    kfc()
    println(retained.a.first.y)
    println(total)
}
'''


with tempfile.TemporaryDirectory(prefix='objects2918-') as td:
    work=Path(td)
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
    env.update(KUN_NO_CACHE='1',KUN_CACHE_DIR=str(work/'cache'),KUN_NATIVE_BACKEND='register')
    compare('cold',BASE+RUN.replace('intval','7'),b'100\n413\n')
    compare('hot',BASE+RUN.replace('intval','60'),b'100\n3540\n',scoped=True)
    compare('step',BASE+RUN.replace('intval','20').replace('let retained','gcstep(8);let retained'),
            b'100\n1180\n')
    compare('visible',BASE+RUN.replace('intval','30').replace('println(total)','println(total);println(blocks())'),None)
    compare('escaping',BASE+'''
fn choose(r:row)->atom{return r.second}
fn select(t:top)->atom{return choose(t.b)}
fn main(){
    let p=select(make())
    let i=0
    while i<20 {
        p=select(make())
        p.y=i
        i=i+1
    }
    let later=make()
    kfc()
    println(p.y)
    println(later.b.second.y)
}
''',b'19\n17\n')
    compare('effects',BASE+'''
fn noisy()->top {print(1);return new top(small(),small())}
fn main(){
    let i=0
    let x=0
    while i<12 {x=fold(noisy());i=i+1}
    println(x)
}
''',b'11111111111159\n')
    compare('fresh_replay','''
fn increment(a:ints){a[0]=a[0]+1}
fn run(n:int)->int{
    let a=array(int,1024)
    let i=0
    while i<n{increment(a);i=i+1}
    if n==12 {println(a[0])}
    return a[0]
}
fn main(){
    let k=1
    let total=0
    while k<=12 {total=total+run(k);k=k+1}
    println(total)
}
''',b'12\n78\n',lean=True)
    compare('alias_replay','''
fn alter(a:ints,b:ints,n:int)->int{
    let i=0
    while i<n {a[1]=b[1]+1;i=i+1}
    return a[1]
}
fn main(){
    let v=array(int,100)
    let i=0
    while i<10 {
        let n=1
        if i==9 {n=260}
        alter(v,v,n)
        i=i+1
    }
    println(v[1])
}
''',b'269\n',lean=True)
    compare('bounds','''
fn travel(a:ints,n:int)->int{
    let k=0
    while k<n {k=k+1}
    return a[k]
}
fn main(){
    let a=array(int,9)
    let i=0
    while i<10 {
        travel(a,i)
        i=i+1
    }
}
''',b'',lean=True,error=b'E0302')
