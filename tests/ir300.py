"""Differential checks for native reachability, relocated edges and protocol errors."""
from pathlib import Path
from unittest.mock import patch
import contextlib
import io
import json
import os
import random
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
import kun_ir as ir
import kun_opt as opt

BIN = Path(os.environ.get("KUN_BOOTSTRAP_ROOT") or (ROOT/'bin')).resolve()
TOOL = BIN/'kun-ir'
if not TOOL.is_file():
    raise SystemExit(f"Build bin/kun-ir first or set KUN_BOOTSTRAP_ROOT ({BIN})")

def run(blob, ok=True):
    p = subprocess.run([TOOL],input=blob,capture_output=True,timeout=30)
    if ok:
        assert not p.returncode and not p.stderr, (p.returncode,p.stderr[:200])
        return p.stdout
    assert p.returncode == 65 and not p.stdout, (p.returncode,p.stderr[:300])

def check_graph(graph):
    with patch.dict(os.environ,KUN_NATIVE_PASSES='off'):
        expected = graph.live()
    with patch.object(ir.Graph,'_reference_live',side_effect=AssertionError('unexpected fallback')):
        assert graph.live() == expected
    return sorted(expected)

def check_flow(code, graph=None):
    with patch.dict(os.environ,KUN_NATIVE_PASSES='off'):
        expected = ir.Flow.decode(code,graph)
    with patch.object(ir.Flow,'_reference_decode',side_effect=AssertionError('unexpected fallback')):
        actual = ir.Flow.decode(code,graph)
    assert list(actual.incoming.items())==list(expected.incoming.items())
    assert actual == expected
    return actual

def feed_case(src):
    graph = ir.Graph(opt.parse(src))
    expected = dict(blocks=len(graph.blocks),live=check_graph(graph))
    assert json.loads(run(src.encode())) == expected, src[:120]

def exercise():
    for src in (
        '', ' \t# blank\r\n', 'RET\n', 'LABEL a\nLABEL b\n',
        'JMP d\nLABEL c\nRET\nLABEL d\nCALL c\nHALT 0\n',
        'JMP skip\nLABEL a\nJMP b\nLABEL b\nJMP a\nLABEL skip\nHALT 0\n',
        'HALT 0\nCALL missing\nJZ done\nLABEL done\nHALTV\n',
        'HALT 0\nLABEL x\nLABEL @1\nCALL dead\nRET\nLABEL dead\nRET\n',
        'HALT 0\nJMP end\nLIT 1262895925\nLIT 7\nLABEL end\nRET\n',
        'HALT 0\nJMP end\nLIT 1128813652\nLABEL end\nRET\n',
        '#@ 3 1 f0\nHALT 0\nBEGIN\nJMP x\nLABEL x\nEND\nRET\n',
        'LABEL start\r\nLIT 1 # operand\r\nJZ start\r\nJMP start\r\n',
        'HALT 0\n' + 'RET\n'*23000 + 'LABEL @80\nRET\n'
    ):
        feed_case(src)
    op=ir.Inst('CALL','x',ir.GENERATED)
    # An explicit metadata block is a root but does not call its contents.
    manual=ir.Graph([ir.Block([], [ir.Inst('RET',None,ir.GENERATED)]),
                     ir.Block([], [op], metadata=True),
                     ir.Block(['x'], []), ir.Block([], [], guard=True)])
    assert check_graph(manual)==[0,1,3]
    print('PASS: raw Feed, optimizer flags, linking roots, tape loops and long output')

    position=ir.Position(9,12,'task')
    graph=ir.Graph([ir.Block([], [ir.Inst('LIT',0,position),
                                  ir.Inst('JMP','a',ir.GENERATED)])])
    program=[(16,0),(28,0),(37,0)]
    assert check_flow(program,graph).loops[0].source==position
    assert check_flow(program+[(37,0)],graph).loops[0].source==ir.GENERATED
    boundary=[(16,0)]*640+[(28,0),(28,0),(28,642),(30,0),(29,0),(7,0),(8,0)]
    result=check_flow(boundary)
    assert result.tape and result.incoming[0]==4 and len(result.loops)==1
    assert result.loops[0].stop==640
    report=json.loads(run(b'CHV1'+b''.join(struct.pack('<BI',*x) for x in boundary)))
    assert report=={'tape':1,'incoming':[[0,4],[642,1]],'loops':[[0,640]]}
    check_flow([])
    check_flow([(16,0),(28,0)]*131072)
    print('PASS: 262144 records, repeated targets, implicit HALT, stale source maps and 640-PC limit')

    rnd=random.Random(300)
    for _ in range(48):
        n=rnd.randrange(1,150)
        blocks=[]
        code=[]
        for i in range(n):
            ops=[]
            for j in range(rnd.randrange(5)):
                kind=rnd.choice(['JMP','JZ','CALL','RET','HALTV','LIT','HALT'])
                arg='b'+str(rnd.randrange(n+2)) if kind in ir.BRANCH else 0
                ops.append(ir.Inst(kind,arg,ir.GENERATED))
            blocks.append(ir.Block(['b'+str(i)],ops,rnd.random()<.05,rnd.random()<.05))
            code.append((rnd.choice([16,28,29,30,31,37]),rnd.choice([0,0xffffffff,rnd.randrange(n)])))
        check_graph(ir.Graph(blocks))
        check_flow(code)
    print('PASS: 48 deterministic graph and 48 relocated image comparisons without double execution')

    for broken in [b'KIG1',b'KIF1\1',b'CHV1\1\2',b'BEGIN\n',b'LABEL z\nLABEL z\n',
                   b'KIG1'+struct.pack('<III',1,0,1)+bytes(9)]:
        run(broken,False)
    with tempfile.TemporaryDirectory() as td:
        for content in (None,'#!/bin/sh\nprintf bad\n','#!/bin/sh\nexit 1\n'):
            if content:
                f=Path(td)/'kun-ir'
                f.write_text(content)
                f.chmod(0o755)
            with patch.dict(os.environ,KUN_BOOTSTRAP_ROOT=td):
                for action in (lambda:graph.live(),lambda:ir.Flow.decode(program)):
                    try:
                        action()
                    except RuntimeError as error:
                        assert 'kun-ir' in str(error)
                    else:
                        raise AssertionError('required mode silently continued')
                with patch.dict(os.environ,KUN_NATIVE_PASSES='auto'):
                    assert graph.live()=={0}
                    assert ir.Flow.decode(program).incoming[0]==1
    with patch.dict(os.environ,KUN_PASS_TRACE='1'), contextlib.redirect_stderr(io.StringIO()) as trace:
        graph.live()
        ir.Flow.decode(program)
    assert 'Graph.live native' in trace.getvalue() and 'Flow.decode native' in trace.getvalue()
    print('PASS: malformed input, required/auto/off modes, corrupt or absent tool and pass trace')

if __name__=='__main__':
    with patch.dict(os.environ,KUN_BOOTSTRAP_ROOT=str(BIN),KUN_NATIVE_PASSES='required',KUN_PASS_TRACE='0'):
        exercise()
