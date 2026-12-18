#!/usr/bin/env python3
"""Worker protocol, isolation, validation and a reproducible dispatch benchmark."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os,struct,sys,subprocess as sp,tempfile,time,statistics
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import kun_pass_ipc as ipc
import kun_ir as ir
import b29_egraph as eg
from kun_equiv import parse
BIN=Path(os.getenv('KUN_BOOTSTRAP_ROOT') or ROOT/'bin').resolve()
U=struct.Struct('<I')
environ={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
def packet(b):return U.pack(len(b))+b
def run(tool,data,rc=0):
    p=sp.run([BIN/tool],env=environ,input=data,capture_output=True,timeout=30)
    assert p.returncode==rc,(tool,p.returncode,p.stderr[:180])
    return p.stdout

def protocols():
    req=[ir._graph_request([ir.Block([],[])]),ir._flow_request([(16,1),(28,0),(37,0)])]
    out=b'IR31'+b''.join(packet(run('kun-ir',x)) for x in req)
    assert run('kun-ir',b'\0K31'+b''.join(map(packet,req))+U.pack(0))==out
    g=[eg._request(parse(s)[0],{'x':(-3,3)},128)[0] for s in ['(x+1)*0','x*x+1','x-x']]
    assert run('kun-egraph',b'-31003100\n'+b''.join(g)+b'0\n')==b'EG31'+b''.join(packet(run('kun-egraph',x)) for x in g)
    assert run('kun-ir',b'\0K31'+U.pack(8388609),65)==b'IR31'
    assert run('kun-ir',b'\0K31'+U.pack(30)+b'KIF1',65)==b'IR31'
    assert run('kun-egraph',b'-31003100\n20 1 5\n',65)==b'EG31'
    print('PASS single requests, multi-frame pipes, malformed and truncated packets')

def isolation():
    ipc.close()
    g=ir.Graph([ir.Block([],[ir.Inst('RET',None,ir.GENERATED)]),ir.Block([],[])])
    assert g.live()=={0}
    g.blocks[1].guard=True
    assert g.live()=={0,1}
    g.live().clear()
    assert g.live()=={0,1}
    c=[(16,1),(28,0),(37,0)]
    a=ir.Flow.decode(c)
    a.incoming[0]=99
    where=ir.Position(41,7,'second')
    other=ir.Graph([ir.Block([],[ir.Inst('LIT',1,where),ir.Inst('JMP','q',ir.GENERATED)])])
    b=ir.Flow.decode(c,other)
    assert b.incoming[0]==1 and b.loops[0].source==where
    first=eg.optimize(parse('x*1')[0],{'x':(1,10)})
    first.graph.nodes.clear()
    second=eg.optimize(parse('y*1')[0],{'y':(1,10)})
    assert second.graph.nodes and second.result==('var','y')
    assert second.graph.transport=='cache'
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=pool.map(lambda i:ir.Flow.decode([(16,i),(28,0)]).incoming[0],range(40))
        assert list(results)==[1]*40
    info=ipc.stats()
    assert info.get('spawn')==2 and info['cache']>=4 and info['reuse']>=40,info
    children=[s.child for s in ipc._SESSIONS.values()]
    ipc.close()
    assert all(p.poll() is not None for p in children)
    print('PASS two processes, fresh source maps, variable renaming, immutable replies, threads and reaping')

def replacements():
    with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,KUN_BOOTSTRAP_ROOT=td):
        root=Path(td)
        def install(text):
            t=root/'tmp'
            t.write_text('#!'+sys.executable+'\n'+text)
            t.chmod(0o755)
            t.replace(root/'kun-ir')
        g=ir.Graph([ir.Block([],[])])
        # A legacy tool consumes EOF, so an unrecognized hello must not
        # prevent a valid single-request execution under "required".
        install("import sys\nsys.stdin.buffer.read()\nsys.stdout.buffer.write(b'KGO1\\1\\0\\0\\0\\1')\n")
        assert g.live()=={0}
        # A recognized protocol with an oversized response must fail, not
        # silently retry a legacy invocation or reuse the earlier answer.
        install("import os\nos.read(0,4)\nos.write(1,b'IR31')\nos.read(0,4)\nos.write(1,b'\\xff'*4)\n")
        try:g.live()
        except RuntimeError:pass
        else:raise AssertionError('oversized reply accepted')
        assert not ipc._SESSIONS
        with patch.dict(os.environ,KUN_NATIVE_PASSES='auto'):
            assert g.live()=={0}
        before=ipc.stats().copy()
        with patch.dict(os.environ,KUN_NATIVE_PASSES='off'):
            assert g.live()=={0}
        assert ipc.stats()==before
        install("import os,time\nos.read(0,4)\nos.write(1,b'IR31')\ntime.sleep(4)\n")
        try:ipc.invoke(root/'kun-ir','ir',b'KIF1',bytes,0.05,64)
        except TimeoutError:pass
        else:raise AssertionError('no timeout')
        assert not ipc._SESSIONS
    print('PASS legacy negotiation, replacement, failed response, auto/off/required and timeout')

def bench():
    for repeat in (False,True):
        cases=[]
        for i in range(60):
            v=i%3 if repeat else i
            b=ir.Block(['first'],[ir.Inst('CALL','f'+str(j),ir.GENERATED) for j in range(30)])
            blocks=[b]+[ir.Block(['f'+str(j)],[ir.Inst('RET',None,ir.GENERATED)],guard=v==j) for j in range(64)]
            code=[(16,j) for j in range(128)]+[(28,v),(37,0)]
            expr=('+',('*',('var','x'),('num',v+2)),('*',('var','x'),('num',9)))
            cases.append((ir.Graph(blocks),code,expr))
        samples={'off':[],'on':[]}
        expected=None
        for k in range(5):
            for mode in (['off','on'] if k%2==0 else ['on','off']):
                ipc.close()
                with patch.dict(os.environ,KUN_PASS_IPC=mode):
                    t=time.perf_counter_ns()
                    result=[(g.live(),ir.Flow.decode(c),eg.optimize(e,{'x':(0,83)}).result) for g,c,e in cases]
                    ipc.close()
                    samples[mode].append(round((time.perf_counter_ns()-t)/1e6,3))
                if expected is None:expected=result
                assert result==expected
        print('repeated' if repeat else 'unique',samples,
              {k:statistics.median(v) for k,v in samples.items()})

if __name__=='__main__':
    with patch.dict(os.environ,KUN_NATIVE_PASSES='required',KUN_PASS_IPC='on',KUN_PASS_TRACE='0',KUN_BOOTSTRAP_ROOT=str(BIN)):
        protocols()
        isolation()
        replacements()
        if '--bench' in sys.argv:bench()
        ipc.close()
