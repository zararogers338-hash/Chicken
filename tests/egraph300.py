"""Exercise Kun-native saturation, method selection, range checks and self-use."""
from pathlib import Path
from unittest.mock import patch
import os, sys, re, hashlib, random, tempfile, subprocess as sp, json
base=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(base/'tools'))
import b29_egraph as eg
from kun_equiv import parse
from b29_types import MIN,MAX

def evaluate(tree,x,y):
    tag,a=tree[:2]
    if tag=='var':return x if a=='x' else y
    if tag=='num':return a
    l=evaluate(a,x,y);r=evaluate(tree[2],x,y)
    v=l+r if tag=='+' else l-r if tag=='-' else l*r
    if not MIN<=v<=MAX:raise ArithmeticError()
    return v

def outcome(tree,x,y):
    try:return evaluate(tree,x,y)
    except ArithmeticError:return 'overflow'

def run(*cmd,packet=b'',env=None,expect=0):
    p=sp.run(cmd,cwd=w,input=packet,env=env,timeout=70,capture_output=True)
    assert p.returncode==expect,(cmd,p.returncode,p.stdout[:160],p.stderr[-470:])
    return p

worker=base/'bin/kun-egraph'
kun=base/'bin/kun'
os.environ.update(KUN_NATIVE_PASSES='required',KUN_BOOTSTRAP_ROOT=str(worker.parent))
assert worker.is_file()
expr='(x+7)*3+(7+x)*5'
tree=parse(expr)[0];ranges={'x':(0,99999)}
graph=eg.optimize(tree,ranges)
assert graph.status=='REDUCED' and graph.graph.native
assert graph.graph.rules['factor'] and eg.cost(graph.result)==7
assert eg.optimize(tree,ranges,2).status=='BUDGET'
assert eg.optimize(tree,{'x':(MIN,MAX)}).status=='UNPROVEN'
assert eg.optimize(parse('(x-8)*0')[0],{'x':(MIN,MAX)}).status=='UNPROVEN'
assert eg.optimize(parse('(x*0)+1')[0],{'x':(MIN,MAX)}).result==('num',1)
assert eg.optimize(parse('x*x')[0],{'x':(-3037000500,3037000500)}).status=='UNPROVEN'
assert eg.optimize(parse('x*x')[0],{'x':(-3037000499,3037000499)}).status=='UNCHANGED'
assert eg.optimize(parse('x*1')[0],{'x':(MIN,MAX)}).result==('var','x')
assert eg.optimize(parse('x*(-1)')[0],{'x':(MIN,MAX)}).status=='UNPROVEN'
assert eg.optimize(parse('x*(-1)')[0],{'x':(MIN+1,MAX)}).status=='UNCHANGED'
rng=random.Random(3001218)
def randomtree(depth):
    if depth==0 or rng.randrange(5)==0:
        return rng.choice([('var','x'),('var','y'),('num',rng.choice([MIN,MAX,-7,-1,0,1,2,3,65535]))])
    return (rng.choice('+-*'),randomtree(depth-1),randomtree(depth-1))
shrunk=0;compared=0;overflow=0
for n in range(320):
    t=randomtree(n%4)
    if n%2==0:t=('+',('*',t,('num',3)),('*',t,('num',5)))
    x,y=((-4,9),(-7,11)) if n%3 else ((MIN,MAX),(MIN,MAX))
    boxes={'x':x,'y':y}
    report=eg.optimize(t,boxes)
    assert report.graph.native
    if report.status=='REDUCED':
        assert eg.cost(report.result)<eg.cost(t)
        shrunk+=1
    else:assert report.result==t
    for a in (x[0],x[0]+1,-1,0,1,x[1]-1,x[1]):
        for b in (y[0],y[0]+1,-1,0,1,y[1]-1,y[1]):
            before=outcome(t,a,b)
            assert outcome(report.result,a,b)==before
            overflow+=before=='overflow'
            compared+=1
assert shrunk>45 and overflow>500
print('PASS Kun egraph:',shrunk,'rewrites,',compared,'independent i64 values,',overflow,'overflow paths')
with tempfile.TemporaryDirectory() as folder:
    w=Path(folder)
    request=eg._request(tree,ranges,128)[0]
    raw=run(worker,packet=request).stdout
    assert raw.startswith(b'EG300 0 ')
    for bad in [b'0 1 1 2',b'1000 1 1 2',b'1 1 5',b'1 1 2 0 8 7',b'1 1 1 9223372036854775808',b'1 1 1 -9223372036854775809',b'1 3 2 0 1 2 2 0 2 3 3']:
        run(worker,packet=bad,expect=65)
    with patch.dict(os.environ,KUN_BOOTSTRAP_ROOT=folder):
        try:eg.optimize(tree,ranges)
        except RuntimeError:pass
        else:raise AssertionError('required mode failed to detect missing worker')
        fake=w/'kun-egraph'
        fake.write_text("#!/bin/sh\nprintf 'EG300 0 0 1 1 1\\n0 0 0 0 0 0 0 0\\n0 1 7 0 7 7 0 0\\n'\n")
        fake.chmod(0o755)
        trial=eg.optimize(tree,ranges)
        assert trial.result==tree and trial.status=='UNPROVEN','independent proof must reject a bogus constant'
        fake.unlink()
        with patch.dict(os.environ,KUN_NATIVE_PASSES='auto'):
            assert eg.optimize(tree,ranges).result==graph.result
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
    env.update(KUN_NATIVE_PASSES='required',KUN_PASS_TRACE='1',KUN_CACHE_DIR=str(w/'cache'))
    r=run(kun,'egraph',expr,'--range','x=0..99999','--json',env=env)
    assert json.loads(r.stdout)['engine']=='kun'
    assert b'engine=kun status=REDUCED' in r.stderr
    run(kun,'bytecode','--force',base/'src/kun-egraph.kun','stage.cvm',env=env)
    assert run(base/'seed/egg-system','stage.cvm',packet=request).stdout==raw
    # Exercise the non-Python bootstrap path too. Do not mask failures of
    # the worker by invoking an external reference implementation.
    disabled=w/'no-python';disabled.mkdir()
    for name in ['python','python3']:
        guard=disabled/name
        guard.write_text("#!/bin/sh\ntouch \"$CHECK_FOR_PYTHON\"\nexit 71\n")
        guard.chmod(0o755)
    no_python=dict(env,PATH=str(disabled)+os.pathsep+env['PATH'],CHECK_FOR_PYTHON=str(w/'unexpected'))
    boot=w/'bootstrap-egraph'
    run(kun,'build','--bootstrap','--force',base/'src/kun-egraph.kun',boot,env=no_python)
    assert run(boot,packet=request,env=no_python).stdout==raw and not (w/'unexpected').exists()
    for k in range(2):
        path=w/('stage'+str(k))
        path.mkdir()
        rebuilt=path/'kun-egraph'
        r=run(kun,'build','--b29','--opt-stats','--force',base/'src/kun-egraph.kun',rebuilt,env=env)
        assert b'engine=kun status=REDUCED' in r.stderr and re.search(rb'egraph_saved=[1-9]',r.stderr),r.stderr[-1600:]
        if k:assert str(previous).encode() in r.stderr
        env['KUN_BOOTSTRAP_ROOT']=str(path)
        for tool in ('kun-ir','kun-feed-opt','kun-chn3','kun-ssa'):
            (path/tool).write_bytes((base/'bin'/tool).read_bytes())
            (path/tool).chmod(0o755)
        assert run(rebuilt,packet=request).stdout==raw
        if k:assert rebuilt.read_bytes()==previous.read_bytes()
        previous=rebuilt
    print('PASS Kun egraph: standalone protocol, malformed input, proof rejection, VM agreement and Python-free bootstrap plus two B-29 self builds',hashlib.sha256(previous.read_bytes()).hexdigest())

