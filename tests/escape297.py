"""Verify local alias elimination and its conservative escape boundaries."""
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
KUN = ROOT/'bin/kun'
VM = ROOT/'seed/egg-system'
PAIR = 'struct pair { x: int, y: int }\n'


def run(*args, good=True):
    cmd = subprocess.run(args, cwd=td, env=env, input=b'', capture_output=True, timeout=20)
    if good and cmd.returncode:
        raise AssertionError((args, cmd.returncode, cmd.stdout[:100], cmd.stderr[:400]))
    return cmd.returncode, cmd.stdout, cmd.stderr


def compare(label, source, expect, counts, *, check=False, error=None, ir=False):
    path = td/(label+'.kun')
    path.write_text(source, encoding='utf-8')
    flags = ['--checked'] if check else []
    app, code, ref = (td/(label+suffix) for suffix in ('.native','.cvm','.ref'))
    run(KUN,'bytecode',*flags,path,ref)
    _,_,stats = run(KUN,'bytecode','--opt-stats',*flags,path,code)
    _,_,native = run(KUN,'build','--b29','--opt-stats',*flags,path,app)
    for output in (stats,native):
        line = next(s for s in output.decode().splitlines() if s.startswith('Kun SROA:'))
        fields = {k:int(v) for k,v in re.findall(r'(\w+)=(\d+)', line)}
        assert all(fields[k] == v for k,v in counts.items()), (label, line, counts)
    if ir:
        assert b'CALL gc_alloc ' in run(KUN,'ir',path)[1]
        assert b'CALL gc_alloc ' not in run(KUN,'ir','-O',path)[1]
    obs = [run(*cmd, good=False) for cmd in ((VM,ref),(VM,code),(app,))]
    assert obs[0] == obs[1] == obs[2], (label, obs)
    rc,out,err = obs[0]
    if error:
        assert rc == 70 and error in err, (label,obs)
    else:
        assert rc == 0, (label,obs)
    if expect is not None:
        assert out == expect, (label,obs)


with tempfile.TemporaryDirectory(prefix='kun-sroa-') as folder:
    td = Path(folder)
    env = {k:v for k,v in os.environ.items() if not k.startswith(('KUN_', 'CHICKEN_', 'EGG_'))}
    env.update(KUN_NO_CACHE='1', KUN_CACHE_DIR=str(td/'cache'), KUN_NATIVE_BACKEND='register')
    demo = (ROOT/'examples/escape297.kun').read_text()
    compare('demo',demo,b'10000200000\n',
            dict(records=2,fields=4,reads=4,aliases=2,composed=2,dead=0),ir=True)
    compare('branches',PAIR+'''
fn emit(i: int) -> int { print(i); return i }
fn main() {
    let __ksr1 = 5
    let x = new pair(emit(1),emit(2))
    let y: pair = x
    if y.x < __ksr1 {
        let later = y
        let next = new pair(later.y + emit(3), x.x + emit(4))
        let alias = next
        println(alias.x + next.y)
    } else {
        let other = x
        println(other.x)
    }
}''',b'123410\n',dict(records=2,aliases=4,composed=2,reads=6),check=True,ir=True)
    compare('unused',PAIR+'''
fn emit(i: int) -> int { print(i); return i }
fn main() {
    let unused = new pair(emit(4), emit(9))
    let alias = unused
    println(3)
}''',b'493\n',dict(records=1,dead=1,reads=0,aliases=1),ir=True)
    # The throw is in a field nobody reads, inside a composed constructor.
    for checked in (False,True):
        compare('trap'+str(checked),PAIR+'''
fn main() {
    let p = new pair(5,0)
    let q = p
    println(q.x)
    let r = new pair(q.x,8 / q.y)
    println(r.x)
}''',b'5\n',dict(records=2,aliases=1,composed=2),check=checked,error=b'E0303')
    print('PASS: transitive alias reads, constructor composition, unused effects, source positions and verified allocation removal.')

    # One escaping alias invalidates the entire originating object group.
    keep = dict(records=0)
    init = 'fn main() { let p=new pair(2,3); let q=p; let r:pair=q; '
    compare('mutation',PAIR+init+'if p.x == 2 { r.x=11 }; println(p.x+q.x) }',b'22\n',keep)
    compare('assignment',PAIR+init+'q=new pair(9,8); println(p.x+q.x+r.x) }',b'13\n',keep)
    compare('call',PAIR+'fn change(a: pair) { a.y=77 }\n'+init+'change(r); println(p.y) }',b'77\n',keep)
    compare('returned',PAIR+'''
fn make() -> pair { let p=new pair(6,7); let q=p; let r=q; return r }
fn main() { let v=make(); println(v.x) }
''',b'6\n',keep)
    compare('container',PAIR+'struct wrapper { nested: pair }\n'+init+
            'let h=new wrapper(r); h.nested.y=44; println(q.y) }',b'44\n',keep)
    compare('observer',PAIR+'fn seen() -> int { return blocks() }\n'+init+
            'println(seen()); println(r.x) }',None,keep)
    compare('mixed',PAIR+init+
            'r.x=11; let other=new pair(p.x,3); let a=other; println(a.x+a.y) }',b'14\n',
            dict(records=1,aliases=1))
    compare('strings','''struct user { id:int, tag:string }
fn main() { let p=new user(3,"tag"); let q=p; println(q.id) }
''',b'3\n',keep)
    print('PASS: escape through writes, calls, returns and nested fields, KFC observer veto and independent groups.')
