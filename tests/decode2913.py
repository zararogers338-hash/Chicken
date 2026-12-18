"""Check decoded shape, code boundaries, helper identity and eligibility."""
from pathlib import Path
import os
import struct
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import b29_nest_decode as nest
from kun_native import Emitter, read_program
from kun_ir import Flow, Graph
import kun_gc271
import kun_opt


def lower(kun):
    def call(name,blob):
        env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
        return subprocess.run([ROOT/'bin'/name],cwd=ROOT,input=blob,env=env,
                              check=True,capture_output=True,timeout=30).stdout
    hcl=call('kun-front',kun.encode())
    feed=call('kun-high',hcl).decode()+(ROOT/'view/aviary.feed').read_text()
    blocks=kun_opt.optimize(kun_opt.parse(feed),kun_opt.Stats())
    opt='\n'.join(kun_opt.emit(blocks))+'\n'
    e=Emitter(read_program(call('kun-feed25',opt.encode())),{})
    e.graph=Graph(blocks)
    e.flow=Flow.decode(e.code,e.graph)
    e.gc_hints=kun_gc271.identify(feed,opt,(ROOT/'seed/egg-app').read_bytes())
    e.kun_unit=e.b29=True
    return e


def main_heads(e):
    positions=e.graph.sources()
    return [p for p in nest.heads(e) if positions[p].name=='main']


def fault(e,head,p,op,arg=0):
    old=e.code[p]
    try:
        e.code[p]=(op,arg)
        e.flow=Flow.decode(e.code,e.graph)
        assert nest.decode(e,head) is None,(p,old,op,arg)
    finally:
        e.code[p]=old
        e.flow=Flow.decode(e.code,e.graph)


example="""fn main() {
    let a=array(float,54)
    let b=array(float,54)
    let i=0
    let j=8
    while i<6 {
        j=8
        while j>=0 {
            let pos=i*9+j
            b[pos]=a[pos]+1.25*float(i+1)
            if j<8 && b[pos]>0.0 {
                a[pos]=b[pos]/float(j+1)
            }
            j=j-1
        }
        i=i+1
    }
    i=0
    while i<len(a) {
        if i%5==0 || i%11==2 {
            a[i]=b[i]
        }
        i=i+1
    }
    println(a[0])
}
"""
e=lower(example)
outer,inner,last=main_heads(e)
first,exit_pc=nest.decode(e,outer)
second,inner_exit=nest.decode(e,inner)
assert first[0]=='loop' and first[2][1]==second
assert inner_exit<exit_pc and e.code[exit_pc-1]==(28,outer)
assert second[1]==('op',26,('op',67,('var',4),('lit',0)),('lit',0))
assert second[2][-1]==('set',4,('op',63,('var',4),('lit',1)))
assert second[2][0]==('set',5,('op',62,('op',64,('var',3),('lit',9)),('var',4)))
raw=struct.unpack('<Q',struct.pack('<d',1.25))[0]
assert second[2][1][3][3][2]==('lit',raw)
assert second[2][2][0]=='if' and second[2][2][2][0][0]=='if'
assert second[2][2][2][0][2][0][3][1]==72
tail=nest.decode(e,last)[0]
assert tail[1]==('op',67,('var',3),('len',1))
assert tail[2][0][0]=='if' and tail[2][0][3][0][0]=='if'
print('PASS: structured nested counters, signed descent, wide literal, checked division, length and short-circuit arms.')

# Control-flow information always comes from the decoded image, even
# when bytecode edits leave a position map at its previous size.
fault(e,outer,0,28,inner)
fault(e,outer,0,30,inner+1)
fault(e,outer,0,29,inner_exit)
fault(e,outer,0,7)
fault(e,outer,inner_exit-1,28,inner+1)
for name in ('hcl_index','gc_reset','gc_hold_heap'):
    p=next(pc for pc in range(inner,inner_exit)
           if e.code[pc][0]==30 and e.gc_hints.get(e.code[pc][1])==name)
    target=e.code[p][1]
    saved=e.gc_hints.pop(target)
    assert nest.decode(e,outer) is None
    e.gc_hints[target]=saved
    fault(e,outer,p,30,0)
    if name=='hcl_index':
        fault(e,outer,p+1,29,e.code[p+1][1]+1)
        fault(e,outer,p+2,33)
        fault(e,outer,p-1,35)
assert nest.decode(e,outer)==(first,exit_pc)
e.linked_kun=True
assert not nest.heads(e) and nest.decode(e,outer) is None
print('PASS: nested external jumps, malformed access checks, tape effects, unverified helpers and linked images decline.')

long=example.replace('            let pos=i*9+j','            let pos=i*9+j\n'+'            a[pos]=a[pos]+1.5\n'*12)
e=lower(long)
outer,inner,last=main_heads(e)
assert nest.decode(e,outer)[1]-outer>640
assert all(r.head!=outer for r in e.flow.loops)
large=lower(example.replace('            let pos=i*9+j','            let pos=i*9+j\n'+'            a[pos]=a[pos]+1.5\n'*90))
assert len(main_heads(large))==1
for stmt in ('println(i)','let z=array(float,1)','kfc()','if j==2 { exit(1) }','let x=read()'):
    src=example.replace('j=j-1',stmt+'\n            j=j-1')
    e=lower(src)
    outer,inner,last=main_heads(e)
    assert nest.decode(e,outer) is None and nest.decode(e,inner) is None,stmt
    assert nest.decode(e,last)
print('PASS: long structured loop, size budget and rejection of I/O, allocation, explicit collection and exits.')
