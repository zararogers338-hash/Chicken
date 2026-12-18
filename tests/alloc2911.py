"""Differential B-29 List reservation and direct record initialization tests."""
from pathlib import Path
import os, re, subprocess as sp, tempfile, sys

root=Path(__file__).resolve().parents[1]
kun=root/'bin/kun'
source="""
struct Entry {
  index: int
  name: string
  points: int
}
struct Parent {
  child: Entry
  factor: int
}
fn value(item: Parent) -> int {
    return item.factor*(item.child.index+item.child.points+int(len(item.child.name)))
}
fn compute(name: string, ticket: int) {
    let q=List<int>()
    let alias=q
    let i=0
    while i<8197 {
        q.push(i+ticket)
        i=i+1
    }
    println(alias.len())
    println(alias.get(8196))
    let total=0
    i=0
    while i<2000 {
        let e=new Entry(i,name,ticket)
        let x=new Parent(e,1+i%13)
        total=total+value(x)
        i=i+1
    }
    println(total)
}
fn main() {
    compute("abc",int(read()))
}
"""
with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp)
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
    env.update(KUN_CACHE_DIR=str(d/'cache'),KUN_NATIVE_BACKEND='register')
    def run(*cmd,data=b'',**flags):
        p=sp.run(cmd,cwd=d,env=dict(env,**flags),input=data,capture_output=True,timeout=60)
        assert p.returncode==0,(cmd,p.returncode,p.stderr[-700:])
        return p.stdout,p.stderr
    path=d/'example.kun'
    for observer in (False,True):
        path.write_text(source.replace('    println(total)','    println(total)\n    println(blocks())') if observer else source)
        cvm=d/('test'+str(observer)+'.cvm')
        run(kun,'bytecode',path,cvm)
        expected=run(root/'seed/egg-system',cvm,data=b'\x17')
        if not observer:
            oracle=sum((1+i%13)*(i+23+3) for i in range(2000))
            assert expected==(f'8197\n8219\n{oracle}\n'.encode(),b'')
        for mode in ['0','1']:
            for switch in ['on','off']:
                app=d/f"test-{observer}-{mode}-{switch}"
                _,log=run(kun,'build','--b29','--opt-stats',path,app,KUN_KFC3=mode,KUN_ALLOC_FAST=switch)
                stats=dict(re.findall(rb'(\w+)=(\d+)',log))
                active=not observer and switch=='on'
                assert bool(int(stats[b'list_alloc_sites']))==active,log
                assert bool(int(stats[b'record_alloc_sites']))==active,log
                assert run(app,data=b'\x17')==expected
    print("PASS: List growth and alias, nested records, temporary roots, observers and compiler switches agree with VM.")

