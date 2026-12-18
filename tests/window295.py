"""Windowed loads and stores vs independent checked semantics and the original VM.

The same binaries receive normal, empty and exceptional inputs. Reading all
elements back verifies the untouched cells on both sides of each update.
"""
from collections import Counter
from pathlib import Path
import os
import random
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MIN = -(1 << 63)
MAX = (1 << 63) - 1

# Each body is a distinct function so that matching the optimized shape
# does not depend on inlining or propagating a constant test selector.
KERNELS = {
    "peak": ("i + 2 < n", """
        let v = a[i + 1]
        if v > a[i] && v > a[i + 2] { s = s + 1 }"""),
    "reverse": ("i < n - 2", """
        let v = a[i + 1]
        if a[i] < v && a[i + 2] < v { s = s + 1 }"""),
    "smooth": ("i + 1 < len(a)", """
        let v = a[i - 1] + 2 * a[i] + a[i + 1]
        b[i] = v
        s = s + a[i]"""),
    "gaps": ("i + 3 < n", """
        let v = a[i + 3] - a[i]
        s = s + v * v"""),
    "feedback": ("i + 1 < n", """
        let old = a[i + 1]
        b[i + 1] = a[i] + 2
        s = s + (a[i + 1] - old)"""),
    "shift": ("i < n", """
        let v = a[i + 1]
        b[i - 1] = v + 3
        s = s + a[i - 1]"""),
    "mutable": ("i + 2 < n", """
        let v = a[i + 2]
        n = n - 1
        s = s + v"""),
    "skip": ("i < n", """
        let v = a[i]
        if v < 0 && b[i + 1] > v { s = s + 1 }"""),
    "early": ("i < n", """
        let v = a[i]
        if v < 0 { exit(17) }
        s = s + b[i + 1]"""),
    "first": ("i + 1 < n", """
        let v = a[i + 1]
        s = s + v
        b[i + 1] = s"""),
    "ordered": ("i < n", """
        let v = a[i + 1]
        b[i] = v
        println(b[i])
        s = s + a[i + 2]"""),
    "slot": ("i + 1 < n", """
        let v = a[i + 1]
        b[i + 1] = v
        v = v + 3
        s = s + a[i + 1] + b[i + 1] - v"""),
    "forward": ("i + 1 < n", """
        let v = a[i + 1]
        let w = b[i + 1]
        a[i + 1] = w - v
        s = s + a[i + 1] + b[i + 1]"""),
    "checked": ("i + 2 < n", """
        let v = a[i + 1]
        if v > a[i] && v > a[2 + i] { s = s + 1 }"""),
    "large": ("i < n", """
        let v = a[i + 65535]
        s = s + v"""),
    "wide": ("i < n", """
        let v = a[i + 65536]
        s = s + v"""),
    "tail": ("i < n", """
        let v = a[i - 2]
        s = s + v"""),
    "reload": ("i + 1 < n", """
        let v = a[i + 1]
        s = s + a[i + 1] * v
        b[i] = v
        s = s + b[i]"""),
    "orzero": ("i < n", """
        let v = a[i]
        if v >= 0 || b[i + 2] > v { s = s + 1 }"""),
}

PRELUDE = """
fn coord(v: int) -> int {
    if v == 0 { return -9223372036854775808 }
    if v == 1 { return 9223372036854775807i }
    if v == 2 { return 9223372036854775806i }
    if v == 3 { return -65536 }
    if v == 4 { return -65535 }
    if v == 5 { return -65534 }
    return v - 8
}
fn dump(x: ints) {
    let j = 0
    while j < len(x) { println(x[j]); j = j + 1 }
}
"""
MAIN = """
fn main() {
    let key = int(read())
    let m = int(read())
    let k = int(read())
    let first = coord(int(read()))
    let end = coord(int(read()))
    let seed = int(read())
    let alias = int(read())
    let a = array(int, m)
    let b = array(int, k)
    let j = 0
    while j < m {
        a[j] = (j * 17 + seed) % 23 - 11
        j = j + 1
    }
    if seed == 255 {
        a[0] = -9223372036854775808
        a[1] = 9223372036854775807i
        a[2] = 9223372036854775806i
        a[3] = -9223372036854775808
    }
    j = 0
    while j < k { b[j] = 600 - j; j = j + 1 }
    let peer = b
    if alias == 1 { peer = a }
    println(295)
    CALLS
    kfc()
    dump(a)
    dump(b)
}
"""


def program():
    routines, calls = [], []
    for key, (name, (cond, body)) in enumerate(KERNELS.items()):
        init = "9223372036854775807i" if name in ("checked", "first") else "0"
        routines.append(f"""
fn probe_{name}(a: ints, b: ints, first: int, end: int) {{
    let i = first
    let n = end
    let s = {init}
    while {cond} {{{body}
        i = i + 1
    }}
    println(i)
    println(s)
}}
""")
        calls.append(f"if key == {key} {{ probe_{name}(a,peer,first,end) }}")
    return PRELUDE + "".join(routines) + MAIN.replace("CALLS", "\n    ".join(calls))


def checked(v):
    if not MIN <= v <= MAX:
        raise ArithmeticError("E0313")
    return v


def at(a, i):
    if not 0 <= checked(i) < len(a):
        raise ArithmeticError("E0302")
    return a[i]


def oracle(name, m, k, i, n, seed, alias):
    a = [(17*j + seed) % 23 - 11 for j in range(m)]
    if seed == 255:
        a[:4] = [MIN,MAX,MAX-1,MIN]
    b = [600-j for j in range(k)]
    dst = a if alias else b
    s = MAX if name in ("checked", "first") else 0
    lines = [295]

    def result(status, error=b""):
        return status, "".join(f"{x}\n" for x in lines).encode(), error

    def live():
        if name == "reverse":
            return i < checked(n - 2)
        if name == "smooth":
            return checked(i + 1) < m
        offset = {"peak":2, "gaps":3, "feedback":1, "mutable":2, "first":1,
                  "checked":2, "slot":1, "forward":1, "reload":1}.get(name,0)
        return checked(i + offset) < n

    try:
        while live():
            if name in ("peak", "reverse", "checked"):
                v = at(a,i+1)
                hit = at(a,i) < v and at(a,i+2) < v
                s = checked(s + hit)
            elif name == "slot":
                v = at(a,i+1)
                at(dst,i+1)
                dst[i+1] = v
                s += v - 3
            elif name == "reload":
                v = at(a,i+1)
                at(dst,i)
                dst[i] = v
                s += v * (v+1)
            elif name == "forward":
                u, v = at(a,i+1), at(dst,i+1)
                a[i+1] = v - u
                s += a[i+1] + dst[i+1]
            elif name in ("large", "wide", "tail"):
                s += at(a,i+{"large":65535,"wide":65536,"tail":-2}[name])
            elif name == "smooth":
                v = checked(checked(at(a,i-1) + checked(2 * at(a,i))) + at(a,i+1))
                at(dst,i)
                dst[i] = v
                s = checked(s + at(a,i))
            elif name == "gaps":
                s += (at(a,i+3) - at(a,i)) ** 2
            elif name == "feedback":
                old, v = at(a,i+1), at(a,i) + 2
                at(dst,i+1)
                dst[i+1] = v
                s += at(a,i+1) - old
            elif name == "shift":
                v = at(a,i+1)
                at(dst,i-1)
                dst[i-1] = v + 3
                s += at(a,i-1)
            elif name == "mutable":
                s += at(a,i+2)
                n -= 1
            elif name == "skip":
                v = at(a,i)
                s += v < 0 and at(dst,i+1) > v
            elif name == "orzero":
                v = at(a,i)
                s += v >= 0 or at(dst,i+2) > v
            elif name == "early":
                if at(a,i) < 0:
                    return result(17)
                s += at(dst,i+1)
            elif name == "first":
                s = checked(s + at(a,i+1))
                at(dst,i+1)
                dst[i+1] = s
            elif name == "ordered":
                v = at(a,i+1)
                at(dst,i)
                dst[i] = v
                lines.append(dst[i])
                s += at(a,i+2)
            else:
                raise AssertionError(name)
            i = checked(i+1)
    except ArithmeticError as exc:
        return result(70,str(exc).encode())
    lines.extend([i,s,*a,*b])
    return result(0)


def inputs():
    # Feed identical inputs to all kernels. Ragged buffers, plateaus,
    # empty ranges and extreme coordinates force different fallback orders.
    fixed = [
        (0,0,0,0,1), (0,3,0,4,2), (1,1,0,1,0), (2,0,0,2,15),
        (3,3,0,3,7), (4,2,0,4,10), (6,1,1,5,19), (1,0,0,1,18),
        (5,6,-1,5,11), (9,10,1,8,6), (17,17,1,16,17),
        (8,8,8,8,4), (5,3,0,9,13), (3,2,0,MAX,1),
        (9,9,MAX,MAX,3), (9,9,MAX-1,MAX,3), (3,5,MIN,3,1),
        (7,8,2,9,0), (7,8,2,10,0), (8,8,0,3,6), (8,8,0,3,13),
        (4,3,0,MIN,7), (0,0,MIN,MIN,5), (7,0,0,7,0),
    ]
    rng = random.Random(295)
    for _ in range(18):
        m = rng.randrange(3,41)
        fixed.append((m, m+rng.randint(-2,2), rng.randrange(3), m+rng.randint(-2,2), rng.randrange(23)))
    for key,name in enumerate(KERNELS):
        for case in fixed:
            for alias in (0,1):
                yield key, (name,*case,alias)
        if name in ("peak","reverse","checked"):
            yield key, (name,4,0,0,4,255,0)
        if name in ("large", "wide"):
            start = -65535 if name == "large" else -65536
            yield key, (name,2,0,start,start+1,3,0)


def coord(v):
    return {MIN:0, MAX:1, MAX-1:2, -65536:3, -65535:4, -65534:5}.get(v,v+8)


def verify(folder):
    env = {k:v for k,v in os.environ.items() if not k.startswith(("KUN_","CHICKEN_","EGG_"))}
    env.update(KUN_NATIVE_BACKEND="register",KUN_CACHE_DIR=str(folder/"cache"))
    (folder/"probe.kun").write_text(program())
    commands = []
    for flags, suffix in [((), "plain"), (("--checked",), "checked")]:
        for cmd, options, out in [("bytecode",(),suffix+".cvm"), ("build",("--b29",),suffix)]:
            p = subprocess.run([ROOT/"bin/kun",cmd,*options,*flags,"probe.kun",out],cwd=folder,
                               env=env,capture_output=True,timeout=30)
            assert p.returncode == 0, (cmd,flags,p.stderr[:1024])
            commands.append([ROOT/"seed/egg-system",out] if cmd=="bytecode" else [folder/out])

    totals = Counter()
    for key, args in inputs():
        _,m,k,i,n,seed,alias = args
        data = bytes([key,m,k,coord(i),coord(n),seed,alias])
        expected,stdout,error = oracle(*args)
        original = None
        for cmd in commands:
            p = subprocess.run(cmd,cwd=folder,env=env,input=data,capture_output=True,timeout=5)
            seen = p.returncode,p.stdout,p.stderr
            if original is None:
                assert (p.returncode,p.stdout)==(expected,stdout), (args,seen,expected,stdout)
                assert (error in p.stderr if error else not p.stderr), (args,seen,error)
                original = seen
            else:
                assert seen == original, (args,cmd,seen,original)
        totals[error or expected] += 1
    assert set(totals) == {0,17,b"E0302",b"E0313"}, totals
    print(f"PASS: {sum(totals.values())} window inputs across {len(KERNELS)} kernels, "
          "independent oracle vs VM/B-29 in both arithmetic modes, full diagnostics, "
          "aliases, sentinels, ordered writes, exits and short circuits.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        verify(Path(tmp))

