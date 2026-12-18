#!/bin/sh
# Exercise the actual VM and optimized program; no timing assertions.
set -eu
cd "$(dirname "$0")/.."
python3 -I -B - <<'PY'
import math,random,struct,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path('tools').resolve()))
from kun_native import Emitter, read_program, assemble, package
from subprocess import run

root=Path.cwd()
runtime=(root/'seed/egg-app').read_bytes()
def lit(v):
    v &= (1<<64)-1
    if v<1<<32:return [(16,v)]
    return [(16,v>>32),(16,65536),23,(16,65536),23,(16,v&0xffffffff),21]
def fp(x):
    return lit(struct.unpack('<Q',struct.pack('<d',x))[0])
def load(k):return [(17,0),(16,k),21,19]
def save(k):return [(18,1),(17,0),(16,k),21,(17,1),20]
def record(steps):
    return b'CHV1'+b''.join(struct.pack('<BI',*(el if isinstance(el,tuple) else (el,0))) for el in steps)

def loop(steps,first,stop,value,expr,*,inc=1,frame=100000,guard=False,incoming=False):
    steps += lit(frame)+[(18,0)]+lit(83)+[(18,1)]+lit(first)+[(18,frame+1)]+value+[(18,frame+2)]
    start=len(steps)
    tests=load(1)+lit(stop)+[67]
    body=load(2)
    if guard:
        body += [(17,0),(16,524032),27,(29,start+len(tests)+1+len(body)+4+len(expr))]
    body+=expr+save(2)+load(1)+lit(inc)+[62]+save(1)
    end=start+len(tests)+len(body)+2
    steps += tests+[(29,end)]+body+[(28,start)]
    steps += load(2)+[36,(16,32),33,(17,1),36,(16,10),33]
    if incoming:steps.extend([(37,0),(28,start+1)])

def check(d,steps,status=0):
    data=record(steps+[(37,0)])
    cvm=d/'a.cvm'; app=d/'a'
    cvm.write_bytes(data)
    em=Emitter(read_program(data),{})
    asm=em.compile()
    app.write_bytes(package(runtime,data,assemble(asm)))
    app.chmod(0o700)
    p=run([root/'seed/egg-system',cvm],capture_output=True,timeout=10)
    q=run([app],capture_output=True,timeout=10)
    assert p.returncode==status and (p.returncode,p.stdout,p.stderr)==(q.returncode,q.stdout,q.stderr), (
        p.returncode,q.returncode,p.stderr,q.stderr,p.stdout[:90],q.stdout[:90])
    return em.stats

with tempfile.TemporaryDirectory() as work:
    d=Path(work)
    rng=random.Random(271)
    ops=[]
    for div in (1,2,3,4,7,41,63,66,97,137,1<<16,1<<31,(1<<32)-1):
        for op in (65,66):
            n=rng.choice([1,17,99,513,1<<24,(1<<32)-1])
            loop(ops,max(0,n-397),n,lit(0),load(1)+lit(div)+[op,62])
    for n in range(13):
        loop(ops,0,n,lit(3),load(1)+[34,64,62],guard=True)
        loop(ops,n,11,fp(-0.0),load(1)+[76]+fp(0.125)+[71,69])
        loop(ops,n,11,fp(1.25),load(1)+[76]+fp(1.75)+[72,69])
        loop(ops,-6,n,lit(-5),load(1)+lit(3)+[66,62])
    for mul in (0.25, 0.75, 1.5, 0.1, 1e230, -2.0, 0.0, 1e-306):
        for first in (0,1,2,11,12,13):
            loop(ops,first,12,fp(0.0),load(1)+[76]+fp(mul)+[71,69])
            loop(ops,first,11,fp(1.25),load(1)+[76]+fp(mul)+[71,69])
    # The generic loop sees the original branch when the frame guard fails.
    loop(ops,0,5,lit(9),load(1)+[62],guard=True,frame=524040)
    loop(ops,0,37,fp(1.0),load(1)+[76,69],inc=3)
    loop(ops,5,5,fp(math.nan),load(1)+[76,69])
    stats=check(d,ops)
    assert stats['exact_pairs']
    assert stats['range_ops'] and stats['constant_div'] and stats['unrolled'],stats
    blocked=[]
    loop(blocked,2,11,lit(2),load(1)+[62],incoming=True)
    assert check(d,blocked)['loops']==0
    for initial,expr in [
        (lit((1<<63)-1),load(1)+[62]),
        (lit(0),load(1)+lit(0)+[66,62]),
        (lit(0),lit(1<<62)+lit(2)+[64,62]),
        (fp(sys.float_info.max),fp(sys.float_info.max)+[69]),
        (fp(0.0),fp(float('inf'))+[71]),
        (fp(0.0),load(1)+[76]+fp(-0.0)+[72,69]),
        (fp(sys.float_info.max),fp(2.0)+[71]),
    ]:
        steps=[]
        loop(steps,0,8,initial,expr)
        check(d,steps,70)
print('PASS: checked scalar loops, constant quotients/remainders, inline guards, XMM recurrence, partial groups and diagnostic parity.')
PY
