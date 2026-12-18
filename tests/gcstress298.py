"""Cross-generation semantic checks against CHV1 and an independent model.

Only live user data and the first diagnostic are observed. Collection counts,
young-space offsets and reclamation schedules are deliberately unspecified.
"""
from collections import Counter
from pathlib import Path
import os
import re
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parents[1]
KUN = ROOT / "bin/kun"
VM = ROOT / "seed/egg-system"

# Include neighbors on either side of many possible alignment boundaries.
SITES = [0, 1, 7, 15, 31, 32, 63, 64, 65, 127, 128, 255, 256, 511, 512,
         513, 1023, 1024, 2047, 2048, 4095, 4096, 8191, 8192, 8193]
PROGRAM = r'''
import std.string
struct Old {
    words: strs
    row: ints
    extra: strs
    value: string
}

fn label(i: int) -> string {
    return string.concat("鸟\0", string.from_int(i))
}

// Scribble on unrelated memory, in case the collector missed a reference.
fn churn(n: int) {
    let i = 0
    while i < n {
        let a = array(int, 2+i%13)
        if a[0] != 0 { exit(84) }
        a[0] = i + 121
        a[len(a)-1] = i + 3
        i = i + 1
    }
}

fn rewrite(x: Old, slots: ints, turn: int) {
    let alias = x.words
    let i = 0
    while i < len(slots) {
        let idx = slots[i]
        alias[idx] = label(90000 + i)
        if (turn + i) % 5 == 0 {
            alias[idx] = ""
        } else {
            alias[idx] = label(1000*turn + i)
        }
        i = i+1
    }
    let data = array(int, 257)
    data[0] = turn
    data[256] = turn+17
    x.row = data
    let fresh = array(string, 7)
    fresh[6] = label(30000+turn)
    x.extra = fresh
    x.value = label(40000+turn)
}

fn report(x: Old, slots: ints) {
    let i = 0
    while i < len(slots) {
        println(x.words[slots[i]])
        i = i + 1
    }
    println(x.row[0])
    println(x.row[256])
    println(x.extra[6])
    println(x.value)
}

fn change(x: Old) {
    let w = resize(x.words, 9001)
    if w[8999] != "" { exit(86) }
    w[9000] = label(50000)
    x.words = w
    x.row = resize(x.row, 10000)
    if x.row[9999] != 0 { exit(87) }
}

fn references(pace: int) {
    let slots = array(int, SLOTS)
    ASSIGNMENTS
    let b = new Old(array(string, 8194), array(int,1), array(string,1), "")
    let c = b
    kfc()
    let t = 0
    while t < 4 {
        gcstep(2048)
        rewrite(b,slots,t)
        // The setter frame has gone. The old record is the sole owner.
        gcstep(pace)
        churn(3*pace+7)
        report(c,slots)
        if t == 1 { kfc() }
        t = t + 1
    }
    let previous = b.words
    gcstep(1)
    change(c)
    gcstep(pace)
    churn(9*pace+9)
    println(previous[8192])
    println(b.words[9000])
    report(b,slots)
    kfc()
    report(c,slots)
}

fn copy(src: strs, dest: strs) {
    let i = 0
    while i + 1 < len(src) {
        let v = src[i+1]
        dest[i] = v
        i = i+1
    }
}

fn seed_words(a: strs) {
    let source = array(string, 150)
    let i = 0
    while i < len(source) {
        source[i] = label(500+i)
        i = i+1
    }
    copy(source,a)
    a[149] = label(990)
}

fn windows(pace: int) {
    let a = array(string,150)
    let alias = a
    kfc()
    gcstep(4096)
    seed_words(a)
    gcstep(pace)
    churn(3*pace+3)
    copy(alias,a)
    kfc()
    let i = 0
    while i < len(a) {
        println(a[i])
        i = i+1
    }
}

fn populate(xs: List<string>, m: Map<string,string>, t: int) {
    let alias = xs
    let i = 0
    while i < 65 {
        let key = label(700+i)
        let val = label(t*1000+i)
        if t == 1 { alias.push(val) } else { alias.set(i,val) }
        if t == 2 && i%3 == 0 { m.remove(key) }
        m.put(key,label(10000+t*1000+i))
        i = i+1
    }
    alias.push("discard")
    alias.pop()
}

fn counts(m: Map<string,int>) {
    let events = array(string, 257)
    let j = 0
    while j < len(events) {
        events[j] = label(3000+j%121)
        j = j+1
    }
    let i = 0
    while i < len(events) {
        let key = events[i]
        m.put(key,m.get(key,0)+1)
        i = i+1
    }
}

fn containers(pace: int) {
    let xs = List<string>()
    let words = Map<string, string>()
    let histogram = Map<string, int>()
    kfc()
    gcstep(pace)
    populate(xs,words,1)
    counts(histogram)
    kfc()
    gcstep(4096)
    populate(xs,words,2)
    counts(histogram)
    gcstep(pace)
    churn(3*pace+19)
    println(xs.len())
    println(words.len())
    println(histogram.len())
    let i = 0
    while i < 65 {
        println(xs.get(i))
        println(words.get(label(700+i),"missing"))
        i = i+1
    }
    i = 0
    while i < 121 {
        println(histogram.get(label(3000+i),-1))
        i = i+1
    }
    kfc()
    println(xs.get(64))
    println(words.get(label(700),"missing"))
}

// More concurrently reachable references than a small tracing queue can
// hold. An implementation may choose a major cycle to complete this case.
fn mass_store(a: strs) {
    let i = 0
    while i < len(a) {
        if i%2 == 0 { a[i] = "left" } else { a[i] = "right" }
        i = i + 1
    }
}

fn mass() {
    let a = array(string,3073)
    kfc()
    gcstep(4096)
    mass_store(a)
    gcstep(37)
    churn(122)
    let i = 0
    let checksum = 0
    while i < len(a) {
        checksum = checksum + (i+1)*len(a[i])
        i = i+1
    }
    kfc()
    println(checksum)
    println(a[3071])
    println(a[3072])
}

fn main() {
    let pace = int(read())
    let action = int(read())
    if action == 1 { references(pace); return }
    if action == 2 { windows(pace); return }
    if action == 3 { containers(pace); return }
    if action == 5 { mass(); return }
    let b = new Old(array(string,8194),array(int,1),array(string,1),"")
    let slots = array(int,1)
    kfc()
    gcstep(pace)
    rewrite(b,slots,7)
    churn(pace*5+2)
    println(b.value)
    println(b.words[len(b.words)])
}
'''.replace("SLOTS", str(len(SITES))).replace(
    "ASSIGNMENTS", "\n    ".join(f"slots[{j}] = {i}" for j, i in enumerate(SITES)))


def label(x):
    return "鸟\0" + str(x)


def expected(action):
    def report(t):
        return ["" if (i+t)%5==0 else label(1000*t+i) for i in range(len(SITES))] + [
            t, t+17, label(30000+t), label(40000+t)]
    if action == 1:
        lines = [item for t in range(4) for item in report(t)]
        lines += [report(3)[SITES.index(8192)],label(50000)] + report(3)*2
    elif action == 2:
        lines = [label(502+i) for i in range(148)] + [label(990)]*2
    elif action == 3:
        lines = [65,65,121]
        for i in range(65):
            lines += [label(2000+i), label(12000+i)]
        counts = Counter(i%121 for i in range(257))
        lines += [2*counts[i] for i in range(121)] + [label(2064),label(12000)]
    elif action == 5:
        lines = [sum((i+1)*(4+i%2) for i in range(3073)), "right", "left"]
    else:
        lines = [label(40007)]
    return "".join(f"{v}\n" for v in lines).encode("utf-8")


def invoke(*cmd, data=b'', flags=None, build=False):
    p = sp.run(cmd, cwd=d, env=dict(env, **(flags or {})), input=data,
               capture_output=True, timeout=30)
    if build and p.returncode:
        raise AssertionError((cmd, p.returncode, p.stderr[:900]))
    return p.returncode, p.stdout, p.stderr


def check(mode, args):
    cvm = d / (mode + '.cvm')
    invoke(KUN, 'bytecode', *args, src, cvm, build=True)
    engines = [(VM, cvm)]
    for gen in ("0", "1"):
        exe = d / (mode + gen)
        _, _, stats = invoke(KUN, 'build', '--b29', '--opt-stats', *args, src, exe,
                             flags={"KUN_KFC3": gen}, build=True)
        enabled = int(re.search(rb"\bkfc3_sites=(\d+)", stats)[1]) > 0
        assert enabled == (gen == "1"), stats
        engines.append((exe,))
    for action in (1, 2, 3, 4, 5):
        for pace in ((37,) if action == 5 else (1, 7, 41, 151)):
            packet = bytes([pace, action])
            oracle = invoke(*engines[0], data=packet)
            status, out, err = oracle
            assert status == (70 if action == 4 else 0), (mode, packet, status, err)
            assert out == expected(action), (mode, packet, out[:256])
            assert (b"E0302" in err if action == 4 else not err), err
            for cmd in engines[1:]:
                observed = invoke(*cmd, data=packet)
                assert observed == oracle, (mode, packet, cmd, observed[0],
                                             observed[1][:256], observed[2][:256])


with tempfile.TemporaryDirectory(prefix="kun-cards-") as tmp:
    d = Path(tmp)
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("KUN_", "EGG_", "CHICKEN_"))}
    env.update(KUN_NATIVE_BACKEND="register", KUN_CACHE_DIR=str(d/"cache"))
    src = d/"stress.kun"
    src.write_text(PROGRAM, encoding="utf-8")
    check('plain', [])
    check('checked', ['--checked'])
print("PASS: 102 executions across VM and both collectors, cross-card writes, aliases, bulk roots, resize, containers and bounds faults.")

