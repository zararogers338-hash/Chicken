"""Native SSA and typed transfer against the independent 0.30 model."""
from pathlib import Path
from unittest.mock import patch
import contextlib
import io
import os
import random
import subprocess as sp
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import b29_ssa as s
import b29_types as t

BIN=Path(os.getenv('KUN_BOOTSTRAP_ROOT') or ROOT/'bin').resolve()
WORKER=BIN/'kun-ssa'
HEADER=[('read',1),('imm',9),('math',67),('exit',0)]
STEP=[('read',1),('imm',1),('math',62),('write',1)]
WORDS=[0,1,2,7,9,1<<31,(1<<32)-1,1<<32,(1<<63)-1,1<<63,(1<<63)+1,t.MASK-1,t.MASK]
OPS=(21,22,23,24,25,26,27,61,62,63,64,65,66,67,69,70,71,72,73,74)
rng=random.Random(310)

def plan(p):
    return (list(p),p.values,p.reused,p.value_saved,p.types,p.egraph) if p else None

def compare(actions):
    with patch.dict(os.environ,KUN_NATIVE_PASSES='off'):
        ref=t.analyze(actions)
        numbered=plan(s.number(actions))
        chosen=plan(s.candidate(actions))
    # A successful request must not re-enter the Python reference passes.
    with patch.object(t,'_reference_analyze',side_effect=AssertionError('typed fallback')), \
         patch.object(s,'_reference_number',side_effect=AssertionError('number fallback')), \
         patch.object(t,'_transfer',side_effect=AssertionError('Python transfer')):
        assert t.analyze(actions)==ref,(actions,ref)
        assert plan(s.number(actions))==numbered,(actions,numbered)
        with patch.object(t,'_exchange',wraps=t._exchange) as rpc:
            got=plan(s.candidate(actions))
            assert rpc.call_count==1,rpc.call_count
        assert got==chosen,(actions,chosen,got)

def tree(n):
    if n and rng.randrange(4)!=0:
        a=tree(n-1)
        b=[('dup',0)] if rng.randrange(6)==0 else tree(n-1)
        return a+b+[('math',rng.choice(OPS))]
    val=rng.choice(WORDS) if rng.randrange(2) else rng.getrandbits(64)
    src=[('read',rng.randrange(1,8))] if rng.randrange(2) else [('imm',val)]
    if rng.randrange(15)==0:
        src+=[('itof',0)]
    return src

def exercise():
    assert WORKER.is_file(),WORKER
    # Force every endpoint bit pattern across assignments, including trap
    # candidates. Assignments to slot 2 are deliberately loop-carried.
    for k in OPS:
        for a,b in [(1<<63,t.MASK),(t.MASK,0),(t.MASK,2),((1<<63)-1,1),
                    (0,0),(1<<32,1<<32),(7,9)]:
            compare(HEADER+[('read',2),('imm',a),('imm',b),('math',k),
                            ('math',62),('write',2)]+STEP)
    for _ in range(500):
        body=[]
        for i in range(rng.randrange(1,5)):
            body+=tree(3)+[('write',rng.randrange(2,8))]
        compare(HEADER+body+STEP)
    print('PASS: 640 mixed-width and random loops, shared answers and one fused RPC')

    # Commutativity, first available local, overwritten name, and a
    # repeated subtree immediately on the expression stack.
    expr=[('read',2),('read',3),('math',62)]
    duplicate=expr+[('read',3),('read',2),('math',62),('math',64)]
    for body in [duplicate+[('write',4)],
                 expr+[('write',5)]+expr+[('write',4)],
                 expr+[('write',5),('imm',99),('write',5)]+expr+[('write',4)],
                 STEP[:-1]+[('write',3)],
                 [('read',2),('read',1),('imm',9),('math',65),('math',62),('write',2)],
                 [('imm',7),('write',4),('read',1),('read',4),('math',64),('write',5)]]:
        compare(HEADER+body+STEP)
    compare(HEADER+[('read',k) for k in range(2,64)]+[('math',61)]*61+[('write',63)]+STEP)
    compare(HEADER+[('imm',t.MASK),('write',2)]*76+STEP)
    assert t.analyze(HEADER+[('imm',1),('write',2)]*77+STEP) is None
    assert t.analyze(HEADER+[('read',64),('write',2)]+STEP) is None
    assert t.analyze(HEADER+[('dup',0),('write',2)]+STEP) is None
    assert s.number(HEADER+duplicate+[('write',4)]+STEP).reused==1
    print('PASS: live definitions, DUP, constant propagation, induction safety and limits')

    # Corrupt or missing workers are detected on the first request.
    t._close()
    for packet in (b'SSA',b'SSA1\0\xff\0\0',b'SSA1\2\1\0\0\1'+bytes(8)):
        q=sp.run([WORKER],input=packet,capture_output=True,timeout=5)
        assert q.returncode==65 and not q.stdout,(q.returncode,q.stdout)
    with tempfile.TemporaryDirectory() as td:
        with patch.dict(os.environ,KUN_BOOTSTRAP_ROOT=td):
            for content in (None,'#!/bin/sh\nprintf SSO1xx\n','#!/bin/sh\nexit 1\n'):
                if content:
                    helper=Path(td)/'kun-ssa'
                    helper.write_text(content)
                    helper.chmod(0o755)
                try:t.analyze(HEADER+STEP)
                except RuntimeError as exc:assert 'SSA' in str(exc)
                else:raise AssertionError('required pass silently skipped')
                with patch.dict(os.environ,KUN_NATIVE_PASSES='auto'):
                    assert t.analyze(HEADER+STEP)==t._reference_analyze(HEADER+STEP)
    with patch.dict(os.environ,KUN_PASS_TRACE='1'),contextlib.redirect_stderr(io.StringIO()) as trace:
        s.candidate(HEADER+STEP)
    assert 'engine=kun op=number+types' in trace.getvalue()
    print('PASS: checked protocol, required/off/auto, rejection and recovery')

if __name__=='__main__':
    with patch.dict(os.environ,KUN_NATIVE_PASSES='required',KUN_PASS_TRACE='0',
                    KUN_BOOTSTRAP_ROOT=str(BIN),KUN_B29_EGRAPH='off',KUN_B29_EQUIV='auto'):
        exercise()
