"""Preview 4: a successful proof may never skip an original failing test."""
import json, os, subprocess as sp, sys, tempfile
from pathlib import Path
root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'tools'))
from kun_native import Emitter
from kun_ir import induction, Flow, Position, Graph, Block, Inst
import b29_value, b29_ssa

head = [('read',1),('imm',5),('math',67),('exit',0)]
step = [('read',1),('imm',1),('math',62),('write',1)]
assert Emitter.induction is b29_value.induction is induction
assert induction(head+step)==(1,5)
body = head+step[:-1]+[('write',2)]+step
p = b29_ssa.candidate(body)
assert not p or induction(p)==induction(body)
graph = Graph([Block([], [Inst("JMP","label",Position(1,3,"f"))])])
assert Flow.decode([(16,1),(28,0),(37,0)],graph).loops[0].source.row==0

kun=root/'bin/kun'
vm=root/'seed/egg-system'
env = {k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
env.update(KUN_NATIVE_BACKEND='register')

def call(*cmd, data=b'', changes=None, ok=True):
    p=sp.run(cmd,cwd=d,env=dict(env,**(changes or {})),input=data,capture_output=True,timeout=30)
    if ok and p.returncode:
        raise AssertionError((cmd,p.returncode,p.stderr[:900]))
    return p.returncode,p.stdout,p.stderr

def build(name, src, checked=True):
    f=d/(name+'.kun')
    f.write_text(src)
    flags=['--checked'] if checked else []
    call(kun,'bytecode',*flags,f,name+'.cvm')
    _,_,stats=call(kun,'build','--b29','--opt-stats',*flags,f,name,
                   changes={'KUN_B29_EXPLAIN':'1'})
    plans=[json.loads(x[8:]) for x in stats.decode().splitlines() if x.startswith('B-29 IR ')]
    call(kun,'build','--b29',*flags,f,name+'.off',changes={'KUN_B29_EQUIV':'off'})
    return [(vm,name+'.cvm'),(d/name,),(d/(name+'.off'),)], plans

def compare(cmds,key=b'',expected=None,error=None):
    observations=[call(*cmd,data=key,ok=False) for cmd in cmds]
    assert len(set(observations))==1,(cmds,key,observations)
    status,out,err=observations[0]
    if error:
        assert status==70 and error in err,(key,observations[0])
    else:
        assert status==0 and out==expected,(key,observations[0],expected)

with tempfile.TemporaryDirectory() as td:
    d=Path(td)
    env['KUN_CACHE_DIR']=str(d/'cache')
    for expr,valid in [('4294967296-1',False),('4294967296i-1',True),
                       ('4294967295',True),('9223372036854775807i',True),
                       ('-9223372036854775808i',True),('-4294967296',True),
                       ('9223372036854775808i',False),('-9223372036854775809',False)]:
        f=d/'literal.kun'
        f.write_text('fn main() { println('+expr+') }\n')
        status,out,err=call(kun,'run',f,ok=False)
        rc,proof,_=call(kun,'equiv','--',expr,expr,ok=False)
        assert (status,rc)==((0,0) if valid else (65,64)),(expr,status,rc,err)
        if valid:
            assert b'PROVED' in proof
    assert call(kun,'equiv','4294967296i-1','4294967295')[0]==0
    assert call(kun,'equiv','j + 1 <= 1254','j < 1254',ok=False)[0]==1
    print('PASS: shared induction, signed literals, real frontend and overflow counterexample.')

    arms=['i+1 <= len(a)', 'len(a)-i > 0', 'i < n && i < n',
          'i + 1 <= n','n-i > 0','i < len(a) && i < len(b)']
    functions=[]
    main=[]
    for j,expr in enumerate(arms):
        functions.append(f'''fn probe{j}(a: ints, b: ints, n: int) -> int {{
    let i = 0
    let s = 0
    while {expr} {{
        let v = a[i] - b[i]
        s = s + v * v
        i = 1 + i
    }}
    return s
}}''')
        main.append(f'println(probe{j}(a,b,37))')
    program='\n'.join(functions)+'''
fn main() {
    let a = array(int,37)
    let b = array(int,37)
    let i = 0
    while i < 37 { a[i] = 3 * i; b[i] = 2 * i; i = i+1 }
'''+'\n'.join(main)+'''
    let short = array(int,3)
    println(probe5(a,short,37))
}'''
    cmds,plans=build('families',program)
    compare(cmds,expected=((str(sum(i*i for i in range(37)))+'\n')*len(arms)+'45\n').encode())
    streams=[p for p in plans if p['path']=='stream']
    assert len(streams)>=len(arms) and all(p['line'] for p in streams),streams

    faults='''
fn scalar(initial: int) {
    let i = initial
    let x = 0
    while i + 1 <= 5 {
        x = i + 1
        i = i + 1
    }
    println(x)
    println(i)
}
fn main() {
    let key = read()
    let a = array(int, 7)
    let i = 0
    let x = 0
    let hi = 9223372036854775807i
    let lo = -9223372036854775808
    println("start")
    if key == 65u { scalar(hi) }
    if key == 66u {
        i = hi
        while i + 1 <= len(a) { a[i] = i; i = i + 1 }
    }
    if key == 67u {
        i = lo
        while len(a)-i > 0 { a[i] = i; i = i+1 }
    }
    if key == 68u {
        while i+1 <= 8 {
            let v = a[i]
            x = x + v
            i = i + 1
        }
    }
    if key == 69u { scalar(0) }
    if key == 70u { scalar(8) }
    if key == 71u {
        let n = 6
        while i+1 <= n { n = n - 1; a[i] = i; i = i+1 }
        println(i)
    }
    if key == 73u {
        i = lo
        while 5-i > 0 { x = i + 1; i = i + 1 }
    }
    if key == 74u {
        i = lo
        while i-1 < 4 { x = i + 1; i = i + 1 }
    }
    if key == 72u {
        while i < 7 && 1 / i > 0 { a[i] = i; i = i+1 }
    }
}'''
    for j in (0,1):
        cmds,plans=build('faults'+str(j),faults,bool(j))
        for key in b'ABCIJ':
            compare(cmds,bytes([key]),error=b'E0313')
        compare(cmds,b'D',error=b'E0302')
        compare(cmds,b'E',expected=b'start\n5\n5\n')
        compare(cmds,b'F',expected=b'start\n0\n8\n')
        compare(cmds,b'G',expected=b'start\n3\n')
        compare(cmds,b'H',error=b'E0303')
print('PASS: offset, distance, duplicate predicates, short arrays, mutable limits, signed extremes and original diagnostics.')
