#!/usr/bin/env python3
"""Compare baseline bytecode, optimized bytecode and a B-29 executable."""
import os
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KUN = ROOT / 'bin/kun'
VM = ROOT / 'seed/egg-system'


def invoke(*cmd, data=b'', good=True):
    proc = subprocess.run(cmd, cwd=work, env=env, input=data,
                          capture_output=True, timeout=40)
    result = proc.returncode, proc.stdout, proc.stderr
    if good and proc.returncode:
        raise AssertionError((cmd, result))
    return result


def compare(name, text, expected, hits, *, error=None, stdin=b'', checked=False,
            no_alloc=False, inspect=None):
    source = work / (name + '.kun')
    source.write_text(text, encoding='utf8')
    flags = ['--checked'] if checked else []
    ref, opt, elf = (work / (name+ext) for ext in ('.ref', '.opt', '.elf'))
    invoke(KUN, 'bytecode', *flags, source, ref)
    reports = [
        invoke(KUN, 'bytecode', '--opt-stats', *flags, source, opt)[2],
        invoke(KUN, 'build', '--b29', '--opt-stats', *flags, source, elf)[2],
    ]
    for report in reports:
        values = {k: int(v) for k, v in re.findall(r'(\w+)=(\d+)', report.decode())}
        for k, v in hits.items():
            assert values.get(k) == v, (name, k, v, report)
    if no_alloc or inspect:
        ir = invoke(KUN, 'ir', '-O', *flags, source)[1]
        if no_alloc:
            assert b'CALL gc_alloc ' in invoke(KUN, 'ir', *flags, source)[1]
            assert b'CALL gc_alloc ' not in ir
        if inspect:
            assert inspect in ir, (name, inspect)
    results = [invoke(*cmd, good=False, data=stdin) for cmd in ((VM, ref), (VM, opt), (elf,))]
    assert results[0] == results[1] == results[2], (name, results)
    rc, out, err = results[0]
    if expected is not None:
        assert out == expected, (name, out, expected)
    if error:
        assert rc == 70 and error in err, (name, rc, err)
    else:
        assert rc == 0 and not err, (name, rc, err)
    print('PASS', name)


with tempfile.TemporaryDirectory(prefix='calls2914-') as tmp:
    work = Path(tmp)
    env = {k: v for k, v in os.environ.items() if not k.startswith(('KUN_', 'EGG_', 'CHICKEN_'))}
    env.update(KUN_NO_CACHE='1', KUN_CACHE_DIR=str(work/'cache'), KUN_NATIVE_BACKEND='register')
    compare('order', '''
fn emit(x: int) -> int {print(x);return x}
fn mix(x: int, y: int, z: int) -> int {
    let t=z-x
    if t<0 {return t}
    return t*t+z
}
fn main(){
    println(mix(emit(1),emit(2),emit(5)))
    println(mix(int(read()),int(read()),int(read())))
}''', b'12521\n-2\n', {'cfg_inline': 2}, stdin=b'CBA', inspect=b'ki14_')
    compare('recursive', '''
fn combine(n: int) -> int {
    if n<2 {return n}
    return combine(n-1)+combine(n-2)
}
fn sum(a: int,n: int) -> int {
    if n==0 {return a}
    return sum(a+n,n-1)
}
fn main(){println(combine(15));println(sum(0,1500))}
''', b'610\n1125750\n', {'light_frames': 2, 'tail_edges': 1}, inspect=b'kr14_enter_')
    compare('depth', '''fn go(n:int)->int {
 if n==0 {return 0}
 return go(n-1)
}
fn main(){println(go(5000))}
''', b'', {'tail_edges': 1}, error=b'E0311 at 1:1 in go')
    compare('unconditional', '''fn forever(x:int)->int { return forever(x+1) }
fn main(){println(forever(0))}
''', b'', {'tail_edges': 1}, error=b'E0311 at 1:1 in forever')
    compare('overflow', '''fn square_delta(a:int,b:int)->int {
 let d=b-a
 return d*d
}
fn main(){println(square_delta(0,4000000000))}
''', b'', {'cfg_inline': 1}, checked=True, error=b'E0313')
    compare('access', '''
fn exchange(a: ints, i: int, j: int) {
    let t=a[i]
    a[i]=a[j]
    a[j]=t
}
fn loadval(a:ints,k:int)->int {return a[k]+1}
fn main(){
    let x=array(int,2)
    x[0]=8
    x[1]=9
    exchange(x,0,1)
    println(loadval(x,0))
    println(loadval(x,1))
}''', b'10\n9\n', {'access_inline': 3}, inspect=b'_slow')
    compare('bounds', '''fn value(a:ints,i:int)->int {
 return a[i]
}
fn main(){println(value(array(int,3),3))}
''', b'', {'access_inline': 1}, error=b'E0302 at 2:10 in value')
    compare('mutable', '''
struct point{x:int,y:int}
fn emit(x:int)->int{print(x);return x}
fn main(){
    let p=new point(emit(1),emit(2))
    let q=p
    let r:point=q
    let i=0
    while i<5 {
        if i%2==0 {r.x=q.x+p.y} else {q.y=r.y+1}
        i=i+1
    }
    println(p.x)
    println(q.y)
}''', b'1210\n4\n', {'mutable_records': 1, 'extra_aliases': 2, 'field_stores': 2,
                     'removed_records': 1}, no_alloc=True)
    compare('managed', '''
struct box{data:ints,text:string}
fn main(){
    let a=new box(array(int,2),"first")
    let b=a
    let i=0
    while i<1500 {
        b.data=array(int,3)
        a.data[1]=i
        b.text="last"
        i=i+1
    }
    println(a.text)
    println(b.data[1])
}''', b'last\n1499\n', {'managed_records': 1, 'mutable_records': 1, 'removed_records': 1})
    compare('storefault', '''struct pair{a:int,b:int}
fn main(){
 let q=new pair(1,2)
 let r=q
 println(q.b)
 r.a=99/(q.b-2)
 println(q.a)
}''', b'2\n', {'mutable_records': 1}, checked=True, error=b'E0303')
    compare('escapes', '''
struct pair{a:int,b:int}
fn change(x:pair){x.a=7}
fn main(){
    let p=new pair(1,2)
    let q=p
    q.b=9
    change(q)
    let independent=new pair(1,3)
    independent.b=q.b+p.a
    println(independent.b)
}''', b'16\n', {'removed_records': 1, 'mutable_records': 1})
    compare('observed', '''
struct pair{a:int,b:int}
fn inspect()->int{return blocks()}
fn main(){let p=new pair(2,3);p.a=7;println(inspect());println(p.a)}
''', None, {'records': 0})
