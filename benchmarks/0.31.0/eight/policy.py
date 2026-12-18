"""Secondary, reduced inputs. Compare fixed and adaptive numerical region policies."""
from pathlib import Path
import os, statistics as st, hashlib, subprocess as sp, json, tempfile, time
d=Path(__file__).resolve().parent
old=Path(os.getenv('OLD') or d.parents[3]/'Kun-Chicken-0.30.0')
new=Path(os.getenv('KUN_ROOT') or d.parents[2])
cp=int(os.getenv('CPU','8'))
os.sched_setaffinity(0,{cp})
cases=[('plb/secp256k1',['100'],None),('plb/lru',['1000','3000000'],None),('game/nbody',[],5000000),('kostya/brainfuck',[],None)]
data={}
for name,args,N in cases:
    with tempfile.TemporaryDirectory() as td:
        w=Path(td);input_file=(d/'kostya/bench.b') if name.endswith('brainfuck') else Path('/dev/null')
        content=input_file.read_bytes()
        s=w/'program.kun'
        s.write_text((d/(name+'.kun')).read_text().replace('@N@',str(N)))
        base={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
        base['KUN_CACHE_DIR']=str(w/'cache')
        for label,p in [('old',old),('on',new)]:
            sp.run([p/'bin/kun','build','--b29','--force',s,w/label],env=base,cwd=w,capture_output=True,check=True)
        raw={k:[] for k in ['old','on','off']};ref=None
        for o in ['old on off','off old on','on off old','off on old','on old off','old off on']:
            for k in o.split():
                cmd=[w/('on' if k=='off' else k),*args]
                env=(dict(base,KUN_B29_TIERS='off') if k=='off' else base)
                t=time.perf_counter_ns()
                result=sp.run(cmd,cwd=w,env=env,capture_output=True,input=content,check=True,timeout=60)
                raw[k].append(time.perf_counter_ns()-t)
                if ref is None:ref=result.stdout
                assert ref==result.stdout and ref
        med={k:st.median(v)/1e6 for k,v in raw.items()}
        print(name,med,flush=True)
        data[name]=dict(cpu=cp,params=args,N=N,ns=raw,median_ms=med,stdout_sha=hashlib.sha256(ref).hexdigest())
(d/'policy.json').write_text(json.dumps(data,indent=2)+'\n')
