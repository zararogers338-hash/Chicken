"""Check guarded typed SSA against independent word arithmetic and the real VM."""
from pathlib import Path
import os, re, subprocess as sp, sys, tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
from b29_types import (analyze, classify, signed_range, Value, _transfer, MIN, MAX, MASK)
from b29_ssa import candidate

assert classify(21) == ("u64", "u64")
assert classify(62) == ("i64", "i64")
assert classify(71) == ("f64", "f64")
assert classify(67) == ("i64", "bool")
assert classify(30) is None
assert signed_range(62,(MIN,MAX),(1,1)) is None
assert signed_range(64,(0,1000),(-3,-3)) == (-3000,0)

# Check the interval transfer against concrete pairs without using its helpers.
boxes = (("i64",(MIN,MIN+1)), ("i64",(-4,3)), ("i64",(MAX-2,MAX)),
         ("u64",(MAX-1,MAX+2)), ("u64",(MASK-2,MASK)), ("bool",(0,1)),
         ("i64",(1,3)), ("i64",(-3,-1)), ("u64",(1,1)), ("i64",(-1,-1)))
def concrete(op, x, y):
    if op in (24,25,65,66):
        if not y or (op in (65,66) and x==MIN and y==-1):
            return None
        q = x//y
        if (x < 0) != (y < 0) and x % y:
            q += 1
        return q if op in (24,65) else x - q*y
    if op in (26,27,67):
        return int(x == y if op == 26 else x < y)
    n = x+y if op in (21,62) else x-y if op in (22,63) else x*y if op in (23,64) else x^y
    if op in (62,63,64):
        return n if MIN <= n <= MAX else None
    return n & MASK

def interpret(v,op):
    for x in range(v.interval[0],v.interval[1]+1):
        word = x & MASK
        yield word - MASK - 1 if 62 <= op <= 67 and word > MAX else word

checked = 0
for op in (21,22,23,24,25,26,27,61,62,63,64,65,66,67):
    for a in boxes:
        for b in boxes:
            left, right = Value(1,*a), Value(2,*b)
            (lo,hi),safe = _transfer(op,left,right)
            for x in interpret(left,op):
                for y in interpret(right,op):
                    z=concrete(op,x,y)
                    assert (not safe if z is None else lo<=z<=hi), (op,a,b,x,y,z,lo,hi)
                    checked+=1
print("PASS:",checked,"typed interval samples, sign reinterpretation and word wrap.")

head = [("read",1),("imm",9),("math",67),("exit",0)]
step = [("read",1),("imm",1),("math",62),("write",1)]
def body(expr):
    return head+expr+[("write",2)]+step

sum_expr = [("read",2),("read",1),("imm",9),("math",65),("math",62)]
s = analyze(body(sum_expr))
assert s.folds==1 and s.copies==1
assert s.actions==body([("read",2)])
assert [p.slot for p in s.phis]==[1,2]
assert s.phis[0].result.interval==(0,8)
assert s.phis[1].result.interval is None
assert s.phis[1].initial != s.phis[1].result
# An incoming value cannot be assumed to equal a previous iteration's final store.
before = head+[("read",3),("imm",7),("math",62),("write",2),("imm",1),("write",3)]+step
assert analyze(before).actions==before
for expr in ([("imm",MAX),("imm",1),("math",62)],
             [("imm",1<<63),("imm",MASK),("math",66)],
             [("read",3),("imm",0),("math",65)],
             [("imm",1<<63),("imm",0),("math",69)]):
    trap = body(expr+[("imm",0),("math",64)])
    assert analyze(trap).actions==trap
assert analyze(head+[("imm",0),("write",2)]*100+step) is None
assert analyze(body([("read",1),("imm",7),("math",30)])) is None
assert not candidate(body([("read",1),("imm",1),("math",62)]))

src = """
fn mul() -> int {
    let i = 0
    let sum = 0
    while i < 100000 {
        let span = 17
        sum = sum + i * span
        i = i + 1
    }
    return sum
}
fn wrap(x: uint) -> uint {
    let total = 0u
    let i = 0
    while i < 3200 {
        let k = 1u
        total = total + x * k
        i = i + 1
    }
    return total
}
fn bucket() -> int {
    let sum = 0
    let i = 0
    while i < 50000 {
        let q = i / 50000
        sum = sum + q + i
        i = i + 1
    }
    return sum
}
fn main() {
    println(mul())
    println(bucket())
    println(wrap(18446744073709551615u))
}
"""
err = """
fn test(x: int) {
    let i = 0
    let s = 1
    while i < 3 {
        let z = i / 3
        s = (x + 1) * z
        i = i + 1
    }
    println(s)
}
fn main() { println("before"); test(9223372036854775807i) }
"""
kun,vm = ROOT/"bin/kun",ROOT/"seed/egg-system"
with tempfile.TemporaryDirectory() as td:
    d=Path(td)
    env = {k:v for k,v in os.environ.items() if not k.startswith(("KUN_","EGG_"))}
    env.update(KUN_CACHE_DIR=str(d/"cache"),KUN_NATIVE_BACKEND="register")
    def call(*cmd, flags=None, build=False):
        p=sp.run(cmd,cwd=d,capture_output=True,env=dict(env,**(flags or {})),timeout=20)
        if build and p.returncode:
            raise AssertionError((cmd,p.returncode,p.stderr[:1000]))
        return p.returncode,p.stdout,p.stderr

    for n,program,options in (("ok",src,[]),("trap",err,[]),("checked",err,["--checked"])):
        f=d/(n+".kun")
        f.write_text(program)
        call(kun,"bytecode",*options,f,n+".cvm",build=True)
        ref=call(vm,n+".cvm")
        if n=="ok":
            assert ref==(0,b"84999150000\n1249975000\n18446744073709548416\n",b""),ref
        else:
            assert ref[0]==70 and ref[1]==b"before\n" and b"E0313" in ref[2],ref
        for mode in ("on","off"):
            exe=d/(n+"."+mode)
            _,_,msg=call(kun,"build","--b29","--opt-stats",*options,f,exe,
                         flags={"KUN_B29_TYPES":mode},build=True)
            stats=dict(re.findall(r"(\w+)=(\d+)",msg.decode()))
            if n=="ok":
                for field in ("typed_loops","ssa_phi","typed_folds","typed_copies","typed_constants"):
                    assert (int(stats[field])>0)==(mode=="on"),(field,stats)
            assert call(exe)==ref, (n,mode,ref)
print("PASS: loop phis, checked constants, retained first trap, unsigned identities and typed-off parity.")
