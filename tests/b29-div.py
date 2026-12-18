"""Check every quotient and remainder, including the reciprocal correction path."""
from pathlib import Path
import random, os, re, subprocess, tempfile

root = Path(__file__).resolve().parents[1]
kun = root / 'bin/kun'
rng = random.Random(290002)
hi = (1 << 63)-1
divisors = [1, 2, 3, 5, 7, 9, 10, 13, 97, 65537, 2**31-1, 2**32,
            2**32+1, 2**52+1, 2**61-1, 2**62+1, hi-1, hi]
divisors += [rng.randrange(2,hi) for _ in range(40)]
values = [0, 1, -1, -hi-1, hi, hi-1, -(1<<62), 2**31+1, 2**53+1]
values += [x for d in divisors[:16] for x in (d-1,d,-d,hi//d*d-1)]
values += [rng.randint(-hi,hi) for _ in range(48)]

def literal(x):
    if x < 0: return '(-1 - int(%du))' % (-1-x)
    return 'int(%du)' % x

header = """
fn compute(data: ints, den: int) {
    let i = 0
    let out = array(int, len(data))
    while i < len(data) {
        let v = data[i]
        let q = v / den
        let r = v - q * den
        out[i] = q
        data[i] = r
        i = i + 1
    }
    i = 0
    while i < len(data) {
        println(out[i])
        println(data[i])
        i = i + 1
    }
}
"""
# The caller refreshes data after writing the remainders into it.
source = header + "fn fill(a: ints) {\n" + "".join(
    f"    a[{i}] = {literal(x)}\n" for i,x in enumerate(values)) + "}\n"
source += "fn main() {\n    let a = array(int, %d)\n" % len(values)
expected=[]
adjustments=0
for d in divisors:
    source += f"    fill(a)\n    compute(a, {literal(d)})\n"
    for x in values:
        q=abs(x)//d
        if x>=0 and ((x*((2**64+d-1)//d))>>64)>q: adjustments+=1
        if x<0:q=-q
        expected.extend((q,x-q*d))
source += "}\n"
assert adjustments
env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_', 'EGG_'))}
env['KUN_NATIVE_BACKEND']='register'
with tempfile.TemporaryDirectory() as t:
    p=Path(t)
    f=p/'pairs.kun'
    f.write_text(source,encoding='utf8')
    for name,extra in [('fast',{}),('idiv',{'KUN_B29_RECIPROCAL':'off'})]:
        exe=p/name
        build=subprocess.run([kun,'build','--b29','--opt-stats',f,exe],
                             env={**env,**extra},capture_output=True,text=True,timeout=45)
        assert not build.returncode,build.stderr[:1000]
        stats=build.stderr
        assert re.search(r'stream_loops=[1-9]',stats) and re.search(r'divrem_pairs=[1-9]',stats),stats
        assert bool(re.search(r'reciprocal_sites=[1-9]',stats))==(name=='fast'),stats
        actual=list(map(int,subprocess.check_output([exe],timeout=20).splitlines()))
        assert actual==expected,(name,len(actual),len(expected))
print('PASS: %d integer quotient/remainder pairs, including %d one-step corrections, match Python and signed hardware division.'%(len(expected)//2,adjustments))
