"""Real E-graph closure, bounded extraction, independent arithmetic and VM parity."""
from pathlib import Path
import itertools, json, os, random, re, subprocess as sp, sys, tempfile
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'tools'))
import b29_egraph as eg
from kun_equiv import parse
from b29_types import MIN,MAX

# Make two children equal after both parent trees already exist.
g=eg.EGraph({'a':(1,8)})
a=g.insert(('var','a'))
x=g.insert(parse("a+0")[0])
c=g.insert(('num',3))
f=g.add(('*',a,c))
h=g.add(('*',x,c))
fa=g.add(('-',f,c))
ha=g.add(('-',h,c))
assert g.find(fa)!=g.find(ha)
g.merge(a,x,'identity')
g.rebuild()
assert g.find(fa)==g.find(ha) and g.rules['congruence']>=2
assert g.add(('*',c,a))==g.find(f)
g.saturate()
assert eg.size(g.extract(ha))<=5
assert g.rounds<=eg.MAX_ROUNDS and len(g.nodes)<=eg.MAX_NODES

def oracle(t,x,y):
    op=t[0]
    if op=="num":return t[1]
    if op=="var":return x if t[1]=="x" else y
    a=oracle(t[1],x,y)
    b=oracle(t[2],x,y)
    n={"+":a+b,"-":a-b,"*":a*b}[op]
    if not MIN<=n<=MAX:raise ArithmeticError
    return n

def observe(t,x,y):
    try:return oracle(t,x,y)
    except ArithmeticError:return "overflow"

rng=random.Random(296)
def gen(d):
    if d and rng.randrange(4):
        return rng.choice("+-*"),gen(d-1),gen(d-1)
    return rng.choice([('var','x'),('var','y'),('num',rng.choice([-2,-1,0,1,2,5,MAX,MIN]))])

n=changed=0
for j in range(1800):
    t=gen(3)
    if j%3==0:t=('+',('*',t,('num',2)),('*',t,('num',3)))
    grid=[MIN,MIN+1,-1,0,1,MAX-1,MAX] if j%5==1 else [-3,-2,-1,0,1,2,3]
    r=eg.optimize(t,dict.fromkeys(('x','y'),(min(grid),max(grid))))
    assert len(r.graph.nodes)<=eg.MAX_NODES
    if r.status=='REDUCED':
        changed+=1
        assert eg.cost(r.result)<eg.cost(t) and eg.peak(r.result)<=eg.peak(t)
    else:
        assert r.result==t
    for x,y in itertools.product(grid,repeat=2):
        assert observe(t,x,y)==observe(r.result,x,y),(t,r.result,x,y)
        n+=1
assert changed>80,changed
print(f'PASS: congruence closure and cyclic classes, {changed}/1800 reductions and {n} independent i64 comparisons.')

kun=root/'bin/kun'
with tempfile.TemporaryDirectory() as td:
    d=Path(td)
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
    env.update(KUN_NATIVE_BACKEND="register",KUN_CACHE_DIR=str(d/'cache'))
    def call(*args,status=0,data=b'',flags=None):
        p=sp.run(args,input=data,capture_output=True,cwd=d,env=dict(env,**(flags or {})),timeout=30)
        if status is not None:
            assert p.returncode==status,(args,p.returncode,p.stderr[:400])
        return p.returncode,p.stdout,p.stderr
    expr="(i+7)*3+(7+i)*5"
    r=json.loads(call(kun,'egraph','--json',expr,'--range','i=0..99999')[1])
    assert r['status']=='REDUCED' and r['before']==15 and r['after']==7 and r['rules']['factor']
    assert len(r["eclasses"])==r["classes"] < r["nodes"]
    assert any(len(row["members"])>1 for row in r["eclasses"])
    assert call(kun,'equiv',expr,r['result'],'--range','i=0..99999')[0]==0
    for text in ['(i+1)*0','(i*3)-(i*3)','(i-1)+1']:
        assert json.loads(call(kun,'egraph','--json',text,status=2)[1])['status']=='UNPROVEN'
    assert json.loads(call(kun,'egraph','--json',expr,'--range','i=0..4','--max-nodes','2',status=2)[1])['status']=='BUDGET'
    for text in ['x/2','true','a[i]','1u','3.0','read()','x && false']:
        call(kun,'egraph',text,status=64)
    call(kun,'egraph','x+1','--range','z=1..3',status=64)
    source=(root/'examples/egraph.kun').read_text().split('fn main()')[0]
    source+="""
fn trap(x: int) {
    let total = 0
    let i = 0
    while i < 3 {
        total = total + (x + 1) * 0 + (i * 5 + i * 7)
        i = i + 1
    }
    println(total)
}
fn main() {
    let key = read()
    println(weighted(0))
    if key == 65u { trap(9223372036854775807i) }
    if key == 66u { trap(0) }
    if key == 67u { println(weighted(-2)) }
    if key == 68u { println(weighted(9223372036854775807i)) }
}
"""
    f=d/'case.kun'
    f.write_text(source)
    expected=[b'40005200000\n',b'40005200000\n36\n',b'40005200000\n40005200088\n',b'40005200000\n0\n']
    for flags in ([],['--checked']):
        call(kun,'bytecode',*flags,'--force',f,'truth.cvm')
        for mode in ('on','off'):
            _,_,log=call(kun,'build','--b29','--opt-stats','--force',*flags,f,'case',flags=dict(KUN_B29_EGRAPH=mode))
            assert (int(re.search(rb'egraph_loops=(\d+)',log)[1])>0)==(mode=='on'),log
            for i,byte in enumerate(b"ABCD"):
                data=bytes([byte])
                vm=call(root/'seed/egg-system','truth.cvm',data=data,status=None)
                optimized=call(d/'case',data=data,status=None)
                assert vm==optimized and vm[1]==expected[i],(mode,byte,vm,optimized)
                assert vm[0]==(70 if i==0 else 0)
                if i==0:assert b'E0313' in vm[2]
print("PASS: bounded e-graph CLI, unsafe and budget fallback, B-29 on/off vs VM, original overflow and skipped entries.")
