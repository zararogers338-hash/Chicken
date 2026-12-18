"""A live loop-local document and its source move during the second iteration."""
from pathlib import Path
import os, re, tempfile, subprocess as sp
root=Path(__file__).resolve().parents[1]
source=root/'tests/json-move299.kun'
with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp)
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
    env.update(KUN_NATIVE_BACKEND='register',KUN_CACHE_DIR=str(d/'cache'))
    def run(*cmd,data=b'',**flags):
        p=sp.run(cmd,cwd=d,input=data,env=dict(env,**flags),capture_output=True,timeout=45)
        assert p.returncode==0,(cmd,data,p.returncode,p.stderr[-500:])
        return p.stdout,p.stderr
    for mode in ('0','1'):
        app=d/('move-'+mode)
        _,log=run(root/'bin/kun','build','--b29','--opt-stats',source,app,
                  KUN_KFC3=mode,KUN_KFC3_TRACE='1')
        assert b'json_arena_sites=1 ' in log and re.search(rb'compaction_sites=[1-9]',log)
        for t in range(256):
            got,trace=run(app,data=bytes([t]))
            assert got==f'{4*(71+45)+1+t+37+22}\n'.encode(),(mode,t,got)
            if mode=='1': assert re.search(rb' major .* moved=[1-9]',trace),trace
            else: assert not trace
    print('PASS: 256 split heaps in each collector, live JSON arena and source read after relocation, error and reuse.')
