#!/usr/bin/env python3
"""Real KFC records, fallback semantics and differential CHN3 tests."""
from pathlib import Path
import os
import re
import subprocess as sp
import tempfile

ROOT=Path(__file__).resolve().parents[1]
KUN=ROOT/'bin/kun'
VM=ROOT/'seed/egg-system'
BASE_ENV={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}


def run(*cmd, data=b'', ok=True, **flags):
    p=sp.run(cmd,input=data,cwd=work,env=dict(env,**flags),capture_output=True,timeout=90)
    if ok and p.returncode:
        raise AssertionError((cmd,p.returncode,p.stderr[-1500:]))
    return p.returncode,p.stdout,p.stderr


def compare(name,src,*,expect=None,hits=(),error=None,disabled=False,checked=False,stdin=b''):
    path=work/(name+'.kun')
    path.write_text(src)
    cvm=work/(name+'.cvm')
    opts=['--checked'] if checked else []
    run(KUN,'bytecode',*opts,path,cvm)
    ref=run(VM,cvm,ok=False,data=stdin)
    if error:
        assert ref[0]==70 and error in ref[2],(name,ref)
    else:
        assert ref[0]==0 and not ref[2],(name,ref)
    if expect is not None:
        assert ref[1]==expect,(name,ref)
    for gc,mode in [('1','off'),('0','on'),('1','on')]:
        app=work/f'{name}.{gc}.{mode}'
        _,_,log=run(KUN,'build','--b29','--opt-stats',*opts,path,app,
                    KUN_KFC3=gc,KUN_RECORD_PLAN=mode,KUN_RECORD_TRACE='1')
        stats={k:int(v) for k,v in re.findall(rb'(\w+)=(\d+)',log)}
        rc,out,err=run(app,data=stdin,ok=False)
        trace=re.findall(rb'B29 record (build|read) ([0-9]+)\n',err)
        clean=re.sub(rb'B29 record (build|read) ([0-9]+)\n',b'',err)
        assert (rc,out,clean)==ref,(name,gc,mode,ref,(rc,out,clean))
        if mode=='off' or disabled:
            assert not trace and stats[b'record_factory_sites']==0 and stats[b'record_read_sites']==0
        else:
            for action,n in hits:
                assert (action,str(n).encode()) in trace,(name,gc,hits,trace[:12],stats)
    print('PASS',name,flush=True)


LEAF='''
struct leaf {v:int}
struct fork {a:leaf,b:leaf}
struct top {l:fork,r:fork}
fn make(n:int)->leaf {return new leaf(n)}
fn join(a:leaf,b:leaf)->fork {return new fork(a,b)}
fn pair(n:int)->fork {return new fork(make(n),new leaf(n+1))}
fn tree(n:int)->top {return new top(pair(n),pair(n+2))}
fn one(p:leaf)->int {return p.v}
fn two(p:fork)->int {return one(p.a)+one(p.b)}
fn total(p:top)->int {return two(p.l)+two(p.r)}
'''


with tempfile.TemporaryDirectory(prefix='records2915-') as tmp:
    work=Path(tmp)
    env=dict(BASE_ENV,KUN_NO_CACHE='1',KUN_CACHE_DIR=str(work/'cache'),
             KUN_NATIVE_BACKEND='register')
    compare('retained',LEAF+'''
fn main() {
    let first=tree(3)
    let another=tree(9)
    let i=0
    let acc=0
    while i<1300 {
        let item=tree(i)
        item.l.a.v=item.r.b.v
        acc=acc+total(item)
        i=i+1
    }
    kfc()
    println(total(first))
    println(total(another))
    println(acc)
}
''',hits=[(b'build',7),(b'read',3)],expect=f"18\n42\n{sum(4*i+9 for i in range(1300))}\n".encode())
    compare('alias',LEAF+'''
fn main(){
    let seed=make(int(read()))
    let x=make(10)
    let shared=join(seed,seed)
    let y=pair(4)
    shared.a.v=99
    kfc()
    println(shared.b.v)
    println(two(shared))
    println(two(y))
    println(x.v)
}
''',hits=[(b'build',1),(b'build',3)],stdin=b'Q',expect=b'99\n198\n9\n10\n')
    compare('chain','''
struct leaf{v:int}
struct item{p:leaf,v:int}
struct path{p:item,v:int}
fn build(x:int)->path {return new path(new item(new leaf(x),x+1),x*x)}
fn value(t:leaf)->int{return t.v}
fn inspect(t:path)->int {return t.v+t.p.v+value(t.p.p)}
fn main(){
    let p=build(4)
    let q=build(6)
    q.p.p.v=7
    println(inspect(q))
    println(inspect(p))
}
''',expect=b'50\n25\n',hits=[(b'build',3),(b'read',2)],checked=True)
    compare('budget',LEAF+'''
fn main(){
    gcstep(1)
    let v=tree(5)
    let w=tree(8)
    println(total(v))
    println(total(w))
}
''',expect=b'26\n38\n')
    compare('observable',LEAF+'''
fn main(){let v=tree(7);println(blocks());println(total(v));println(cells())}
''',disabled=True)
    compare('effects',LEAF+'''
fn tap(x:int)->int{print(x);return x}
fn side(x:int)->fork{return new fork(make(tap(x)),make(tap(x+1)))}
fn main(){let p=side(1);let q=side(2);println(two(p)+two(q))}
''',expect=b'12238\n')
    compare('producer_overflow',LEAF+'''
fn main(){let p=pair(1);println(two(p));let x=pair(int(9223372036854775807u));println(two(x))}
''',error=b'E0313',expect=b'3\n')
    compare('reader_overflow',LEAF+'''
fn main(){
    let p=join(make(int(9223372036854775807u)),make(1))
    println(two(p))
}
''',error=b'E0313',expect=b'')
