"""Secondary, original scale. Compare fixed and adaptive numerical region policies."""
from pathlib import Path
import os, statistics as st, hashlib, subprocess as sp, json, tempfile, time
d=Path(__file__).resolve().parent

new=Path(os.getenv('KUN_ROOT') or d.parents[2])

cases=[('plb/secp256k1',['2000'],None),('kostya/brainfuck',[],None)]
data={}
def measure(item):
    name,args,N=item
    cpu=19 if args else 23
    os.sched_setaffinity(0,{cpu})
    with tempfile.TemporaryDirectory() as td:
        w=Path(td);input_file=(d/'kostya/mandel.b') if name.endswith('brainfuck') else Path('/dev/null')
        content=input_file.read_bytes()
        s=w/'program.kun'
        s.write_text((d/(name+'.kun')).read_text().replace('@N@',str(N)))
        base={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
        base['KUN_CACHE_DIR']=str(w/'cache')
        for label,p in [('on',new)]:
            sp.run([p/'bin/kun','build','--b29','--force',s,w/label],env=base,cwd=w,capture_output=True,check=True)
        raw={k:[] for k in ['on','off']};ref=None
        for o in ['on off','off on','off on','on off']:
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
        data[name]=dict(cpu=cpu,params=args,N=N,ns=raw,median_ms=med,stdout_sha=hashlib.sha256(ref).hexdigest())
from concurrent.futures import ThreadPoolExecutor
with ThreadPoolExecutor(2) as pool:list(pool.map(measure,cases))
(d/'policy-full.json').write_text(json.dumps(data,indent=2)+'\n')
