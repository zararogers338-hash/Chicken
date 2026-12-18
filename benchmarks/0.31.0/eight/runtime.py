"""Observe five receiver tags, native tiering and fallback outside measured runs."""
from pathlib import Path
import os, subprocess as sp, tempfile, json, hashlib, re
d=Path(__file__).resolve().parent
new=Path(os.getenv('KUN_ROOT') or d.parents[2])
result={}
with tempfile.TemporaryDirectory() as tmp:
    w=Path(tmp)
    for name,answer in (('feedback2917',b'195100\n'),('jit2918',b'11263128867\n'),('jit2918_direct',b'11263128867\n'),('dispatch2916',b'1500001500000\n')):
        group=result[name]={}
        src=new/'examples'/(name.removesuffix('_direct')+'.kun')
        for mode in ['auto','feedback','off']:
            env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
            env.update(KUN_B29_TIER=mode,KUN_TIER_TRACE='1',KUN_CACHE_DIR=str(w/'cache'))
            if name.endswith('_direct'):env['KUN_B29_ACCESSORS']='off'
            binary=w/(name+mode)
            p=sp.run([new/'bin/kun','build','--b29','--force','--opt-stats',src,binary],
                    cwd=w,check=True,capture_output=True,env=env)
            x=sp.run([binary],cwd=w,check=True,capture_output=True,env=env,timeout=30)
            assert x.stdout==answer
            events=[{k:(int(v) if v.isdigit() else v) for k,v in re.findall(r'(\w+)=([^ ]+)',line)}
                       for line in x.stderr.decode().splitlines() if line.startswith('B29 IC ')]
            types=[e['event'] for e in events]
            if mode=='auto':
                assert types.count('compile')==types.count('hot-hit')=={'jit2918':2,'jit2918_direct':3}.get(name,4),(name,types)
                assert all(e['hits']==32 for e in events if e['event']=='compile')
            if mode=='off':assert not events
            if mode=='feedback':assert 'compile' not in types and (name.startswith('jit2918') or 'monomorphic' in types)
            if name=='feedback2917' and mode!='off':assert types[-1]=='megamorphic'
            group[mode]=dict(stdout=x.stdout.decode().strip(),source=hashlib.sha256(src.read_bytes()).hexdigest(),
                           events=events,native=hashlib.sha256(binary.read_bytes()).hexdigest())
            print(name,mode,len(events),'events')
(d/'runtime.json').write_text(json.dumps(result,indent=2)+'\n')
