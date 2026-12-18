"""Check emitted x86 barriers directly, then exercise both backends on Kun."""
import os
from pathlib import Path
import re
import struct
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'tools'))
from kun_native import Emitter, K

env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
os.environ.pop('KUN_KFC_BARRIER',None)
template=(root/'seed/egg-app').read_bytes()
signature=b'KUN25_CALLS'+K.MARKER
assert Emitter.card_offset(template) is not None
assert Emitter.card_offset(template+signature) is None
assert Emitter.card_offset(template.replace(K.GEN_MARKER,b'?'*len(K.GEN_MARKER))) is None
broken=bytearray(template)
struct.pack_into('<i',broken,broken.index(signature)-4,0)
assert Emitter.card_offset(bytes(broken)) is None

# A synthetic dispatch with the same card layout and a short displacement.
# Execute the real emitted instructions (including the upper interior case).
asm=['.intel_syntax noprefix','.text']
for name,delta in [('fast',4096),('legacy',None)]:
    e=Emitter([],{})
    e.kfc3=True
    e.card_delta=delta
    e.barrier('r8','r9')
    assert e.stats['fast_barrier_sites']==int(delta is not None)
    asm.extend((f'.globl {name}',name+':','push rbp','mov rbp,rsi',
                'mov r11,rdi','mov r8,rdx','mov r9,rcx',*e.out,'pop rbp','ret'))
asm.append('.section .note.GNU-stack,"",@progbits')

with TemporaryDirectory() as temp:
    d=Path(temp)
    env.update(KUN_NATIVE_BACKEND='register',KUN_CACHE_DIR=str(d/'cache'))
    def run(*cmd,data=b'',**opts):
        p=sp.run(cmd,input=data,capture_output=True,env=dict(env,**opts),cwd=d,timeout=45)
        assert not p.returncode,(cmd,p.returncode,p.stderr[-650:])
        return p.stdout,p.stderr
    (d/'probe.s').write_text('\n'.join(asm)+'\n')
    run('cc','-O2','-DKUN_RUNTIME=1','-std=c11','-Wall','-Wextra','-Werror',root/'tests/barrier2910.c',
        d/'probe.s','-o',d/'probe')
    print(run(d/'probe')[0].decode(),end='')
    source=root/'benchmarks/preview9/quiet.kun'
    # The VM independently verifies the old-only case after a full collection.
    data=bytes([0,47,212,255])
    run(root/'bin/kun','bytecode',source,d/'quiet.cvm')
    expected=run(root/'seed/egg-system',d/'quiet.cvm',data=data)
    for name,mode in [('kfc2','0'),('legacy','1'),('fast','1')]:
        out=d/name
        _,log=run(root/'bin/kun','build','--b29','--opt-stats',source,out,
                  KUN_KFC3=mode,KUN_KFC_BARRIER=name)
        stats=dict(re.findall(rb'(\w+)=(\d+)',log))
        sites=int(stats[b'barrier_sites'])
        assert (sites>0)==(mode=='1')
        assert int(stats[b'fast_barrier_sites'])==(sites if name=='fast' else 0)
        assert run(out,data=data)==expected
    assert (d/'legacy').read_bytes()!=(d/'fast').read_bytes()
    print('PASS: static card dispatch validation, missing markers, legacy barrier, old-only array rewrites and VM parity.')
