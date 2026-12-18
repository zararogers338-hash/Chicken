#!/bin/sh
# Compiler-generated loops must preserve source diagnostics and result bits.
set -eu
cd "$(dirname "$0")/.."
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
trap 'exit 1' HUP INT TERM
export KUN_NATIVE_BACKEND=register KUN_CACHE_DIR="$d/cache"
unset KUN_B29_EQUIV KUN_B29_SIMD KUN_ARRAY_BACKEND KUN_GC_BACKEND KUN_REFERENCE
python3 -I -B - "$d" <<'PY'
from pathlib import Path
import os, re, sys, subprocess

d = Path(sys.argv[1])
kun = Path.cwd() / "bin/kun"
vm = Path.cwd() / "seed/egg-system"


def call(*cmd, env=None, data=None):
    return subprocess.run(cmd, input=data, capture_output=True, timeout=20, cwd=d, env=env)


def compile_ok(*cmd, env=None):
    p = call(*cmd, env=env)
    if p.returncode:
        raise AssertionError((cmd,p.returncode,p.stderr[:800]))
    return p.stderr.decode()


def build(name, source):
    file = d/(name+".kun")
    file.write_text(source, encoding="utf8")
    compile_ok(kun,"bytecode","-O","--checked",file,name+".cvm")
    args = [kun,"build","--b29","--checked","--opt-stats",file]
    stats = compile_ok(*args,name+".fast")
    plain = compile_ok(*args,name+".ref",env=dict(os.environ,KUN_B29_EQUIV="off"))
    assert "equiv_loops=0 " in plain,plain
    assert "B-29 CHN3:" in stats,stats
    return [(vm,name+".cvm"),(d/(name+".ref"),),(d/(name+".fast"),)],stats


def check(cmds,key=b"",text=None,trap=None):
    results = [call(*cmd,data=key) for cmd in cmds]
    ref = results[0]
    for test in results[1:]:
        assert (test.returncode,test.stdout,test.stderr)==(ref.returncode,ref.stdout,ref.stderr), (
            cmds,key,ref.returncode,ref.stdout[:140],ref.stderr[:200],
            test.returncode,test.stdout[:140],test.stderr[:200])
    if trap:
        assert ref.returncode==70 and trap in ref.stderr,(key,ref)
    else:
        assert ref.returncode==0 and ref.stdout==text.encode(),(key,ref,text)


# Each scalar body deliberately contains a non-power-of-two modulus.
s_conditions = ["i <= 36", "36 >= i", "37 > i", "!(i >= 37)",
                "!(36 < i)", "!!(i < 37)", "i < 37"]
s_defs = []
s_tests = []
s_ans = []
for j,cond in enumerate(s_conditions):
    s_defs.append(f"""
fn scalar{j}(start: int) {{
    let i = start
    let sum = 0
    while {cond} {{
        sum = sum + i % 11
        i = 1 + i
    }}
    println(i)
    println(sum)
}}
""")
    for first in (-3,0,1,33,34,35,36,37,38):
        s_tests.append(f"    scalar{j}({first})")
        total=sum(i%11 if i>=0 else -((-i)%11) for i in range(first,37))
        s_ans.append(f"{max(first,37)}\n{total}\n")
s_source="".join(s_defs)+"\nfn main() {\n"+"\n".join(s_tests)+"\n}\n"
cmds,stats=build("scalar",s_source)
assert int(re.search(r"equiv_loops=(\d+)",stats)[1]) >= len(s_conditions), stats
assert re.search(r"constant_div=[1-9]",stats),stats
check(cmds,text="".join(s_ans))

# Length, dynamic and inclusive bounds, plus vector interiors and tails.
conditions = ["i <= n - 1", "i < last + 1", "i <= last", "last >= i",
              "!(i > last)", "!(last < i)", "i != n", "n != i",
              "len(a) > i", "i <= len(a) - 1", "i < len(a)"]
defs=[]
tests=[]
answers=[]
for j,cond in enumerate(conditions):
    defs.append(f"""
fn rows{j}(n: int, start: int) {{
    let a = array(int, n)
    let last = n - 1
    let i = start
    while {cond} {{
        a[i] = 3 * i - 13
        i = 1 + i
    }}
    println(i)
    let total = 7
    i = start
    while {cond} {{
        total = total + a[i]
        i = 1 + i
    }}
    println(i)
    println(total)
}}
""")
    for n,start in [(0,0),(8,0),(9,0),(27,3),(33,7),(66,1),(257,257)]:
        tests.append(f"    rows{j}({n}, {start})")
        answers.append(f"{n}\n{n}\n{7+sum(3*i-13 for i in range(start,n))}\n")
s="".join(defs)+"\nfn main() {\n"+"\n".join(tests)+"\n}\n"
cmds,stats=build("arrays",s)
for tag in ("equiv_loops", "b29_simd"):
    assert int(re.search(tag+r"=(\d+)",stats)[1])>=2*len(conditions),stats
check(cmds,text="".join(answers))

# The bound depends on a local. A push can run only through the currently
# reserved capacity. In particular it must not append past an inclusive end.
lists="""
fn push(n: int, offset: int) {
    let data = List<int>()
    let alias = data
    let i = offset
    let last = n - 1
    while last >= i {
        data.push(i * 7 - n)
        i = 1 + i
    }
    println(i)
    println(alias.len())
    let size = alias.len()
    i = 0
    let sum = 7
    while i != size {
        sum = sum - alias.get(i)
        i = 1 + i
    }
    println(sum)
}
fn main() {
    push(0,0)
    push(33,3)
    push(128,0)
    push(787,21)
}
"""
cmds,stats=build("list",lists)
assert re.search(r"equiv_loops=[2-9]",stats),stats
check(cmds,text="".join(f"{n}\n{n-i}\n{7-sum(j*7-n for j in range(i,n))}\n"
                       for n,i in [(0,0),(33,3),(128,0),(787,21)]))

faults="""
fn main() {
    let mode = read()
    let high = int(9223372036854775807u)
    let low = -9223372036854775808
    let a = array(int, 19)
    let i = 0
    let total = 0
    let n = 19
    println("before")
    if mode == 65u {
        n = low
        while i <= n - 1 { a[i] = i; i = 1 + i }
    }
    if mode == 66u {
        n = high
        while i < n + 1 { a[i] = i; i = 1 + i }
    }
    if mode == 67u {
        n = high
        while i <= n { a[i] = i; i = 1 + i }
    }
    if mode == 68u {
        i = 6
        n = 3
        while i != n { a[i] = i; i = 1 + i }
    }
    if mode == 69u {
        n = 18
        a[0] = high
        a[1] = 1
        a[2] = -1
        while n >= i { total = total + a[i]; i = 1 + i }
    }
    if mode == 70u {
        n = 18
        while i <= n { a[i] = high + i; i = 1 + i }
    }
    if mode == 71u {
        i = -1
        while i != n { a[i] = i; i = 1 + i }
    }
    if mode == 72u {
        n = high
        i = high
        while i <= n { total = total + 1; i = 1 + i }
    }
    if mode == 73u {
        n = low
        i = low
        while i <= n { total = total + 1; i = 1 + i }
    }
    if mode == 74u {
        i = 4294967295
        while i <= 4294967295 { total = total + 1; i = 1 + i }
    }
    if mode == 75u {
        n = 1
        while i <= n { n = n + 1; i = i + 2 }
    }
    if mode == 76u {
        n = 17
        a[0] = -15
        while i <= n { n = n + a[i]; i = 1 + i }
        total = n
    }
    if mode == 77u {
        i = high - 1
        while i != high { total = total + 1; i = 1 + i }
    }
    if mode == 78u {
        n = low
        while i <= n { a[i] = i; i = 1 + i }
    }
    println(i)
    println(total)
}
"""
cmds,stats=build("boundaries",faults)
assert re.search(r"equiv_loops=[1-9]",stats),stats
for letter in "ABEFH":
    check(cmds,letter.encode(),trap=b"E0313")
for letter in "CDG":
    check(cmds,letter.encode(),trap=b"E0302")
check(cmds,b"I",text="before\n-9223372036854775807\n1\n")
check(cmds,b"J",text="before\n4294967296\n1\n")
check(cmds,b"K",text="before\n4\n0\n")
check(cmds,b"L",text="before\n3\n2\n")
check(cmds,b"M",text="before\n9223372036854775807\n1\n")
check(cmds,b"N",text="before\n0\n0\n")
print('PASS: B-29 scalar and array equivalence, variable limits, swapped increments, overflow and bounds.')
PY
