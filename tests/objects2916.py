"""Differential tests for KFC graph marking, immutable plans and inline allocation."""
import os
import re
import tempfile
import subprocess as sp
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
KUN=ROOT/'bin/kun'
VM=ROOT/'seed/egg-system'


def run(cmd, *, inputs=b'', success=True, **flags):
    result=sp.run(cmd, cwd=work, env=dict(env,**flags), input=inputs,
                  capture_output=True, timeout=120)
    if success and result.returncode:
        raise AssertionError((cmd,result.stdout[-100:],result.stderr[-600:]))
    return result.returncode,result.stdout,result.stderr


def differential(name, source, *, expected=None, inputs=b'', fault=None):
    path=work/(name+'.kun')
    path.write_text(source)
    bytecode=work/(name+'.cvm')
    run([KUN,'bytecode',path,bytecode])
    ref=run([VM,bytecode],inputs=inputs,success=False)
    if fault:
        assert ref[0]==70 and fault in ref[2],(name,ref)
    else:
        assert ref[0]==0 and not ref[2],(name,ref)
    if expected is not None:
        assert ref[1]==expected,(name,ref)
    reports={}
    for mode in ('off','on'):
        exe=work/(name+'-'+mode)
        _,_,stats=run([KUN,'build','--b29','--opt-stats',path,exe],
                      KUN_GC16=mode,KUN_STATIC_RECORDS=mode,KUN_KFC3_TRACE='1',
                      KUN_RECORD_TRACE='1',KUN_BUMP_TRACE='1')
        rc,out,log=run([exe],inputs=inputs,success=False)
        events=[]
        diagnostics=[]
        for line in log.splitlines(keepends=True):
            if line.startswith((b'KFC3 ',b'B29 record ',b'KFC bump')):
                events.append(line)
            else:
                diagnostics.append(line)
        assert (rc,out,b''.join(diagnostics))==ref,(name,mode,ref,out,log[-500:])
        reports[mode]=b''.join(events)
        if mode=='off':
            assert b'wide_gc=1' not in log and b'KFC bump' not in log and b'record static' not in log
    print('PASS',name,flush=True)
    return reports


def forest(height):
    lines=['struct leaf { x:int }']
    child='leaf'
    for d in range(1,height+1):
        lines.append(f'struct node{d} {{a:{child},b:{child},c:{child}}}')
        child=f'node{d}'
    lines.append('fn make0()->leaf { return new leaf(7) }')
    for d in range(1,height+1):
        args=','.join([f'make{d-1}()']*3)
        lines.append(f'fn make{d}()->node{d} {{ return new node{d}({args}) }}')
    return '\n'.join(lines)


with tempfile.TemporaryDirectory(prefix='kfc16-') as tmp:
    work=Path(tmp)
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
    env.update(KUN_NO_CACHE='1',KUN_CACHE_DIR=str(work/'cache'),KUN_NATIVE_BACKEND='register')
    report=differential('retained',forest(7)+'''
fn main(){
    let first=make7()
    first.b.c.a.a.a.c.b.x=77
    let second=make7()
    first.a=second.c
    second.c.a.a.a.a.a.a.x=4
    let i=0
    while i<3 {
        let next=make7()
        if next.a.b.a.a.c.c.a.x!=7 {exit(42)}
        i=i+1
    }
    kfc()
    println(first.a.a.a.a.a.a.a.x)
    println(first.b.c.a.a.a.c.b.x)
}
''',expected=b'4\n77\n')
    assert b'B29 record static' in report['on'] and b'wide_gc=1' in report['on']
    # With the baseline 512 allocation budget at least 30 collections are
    # necessary here. Feedback can back off on a noisy machine, so check
    # semantics and successful paths without a timing threshold.
    print('collections',*(report[k].count(b'KFC3 ') for k in ('off','on')))
    report=differential('wide',forest(7)+'''
fn main(){
    gcstep(128)
    let keep=make7()
    let next=make7()
    keep.c=next.b
    next.b.a.a.a.a.a.a.x=81
    kfc()
    println(keep.c.a.a.a.a.a.a.x)
}
''',expected=b'81\n')
    rows=[line for line in report['on'].splitlines() if line.startswith(b'KFC3 ')]
    assert rows and all(b' budget=128 ' in l for l in rows)
    assert any(b' major ' in l and b'wide_gc=1' in l and
               int(re.search(rb' survivors=(\d+)',l)[1])>2048 and b' nursery_cells=0 ' not in l for l in rows)
    code='''
fn main(){
    let n=int(read())
    let kept=array(int,2)
    kept[1]=67
    let j=0
    let sum=0
    while j<12000 {
        let width=1+j%n
        let a=array(int,width)
        if a[width-1]!=0 || a[0]!=0 {exit(41)}
        a[width-1]=j
        sum=sum+a[width-1]
        j=j+1
    }
    kfc()
    println(kept[1])
    println(sum)
}
'''
    report=differential('reused',code,inputs=b'!',expected=b'67\n71994000\n')
    assert report['on'].count(b'KFC bump\n')>0
    observed=code.replace('    println(sum)','    println(sum)\n    println(cells())\n    println(autos())')
    report=differential('counters',observed,inputs=b'!')
    assert b'KFC bump' not in report['on']
    differential('bounds','''fn main(){
 let a=array(int,2)
 let b=array(int,3)
 println(a[0])
 println(b[3])
}
''',fault=b'E0302')
