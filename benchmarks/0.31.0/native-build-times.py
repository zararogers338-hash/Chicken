"""Compare self-built stages separately from optimized host builds."""
from pathlib import Path
import os,time,statistics,json,hashlib,subprocess as sp,tempfile
root=Path(__file__).resolve().parent
p=Path(os.getenv('KUN_ROOT') or root.parents[1])
b=Path(os.getenv('OLD') or p.parent/'Kun-Chicken-0.30.0')
n=Path(os.getenv('NATIVE') or p.parent/'Kun-Chicken-0.31.0-native')
cpu=int(os.getenv('CPU','10'));os.sched_setaffinity(0,{cpu})
with tempfile.TemporaryDirectory() as td:
    wd=Path(td);out=wd/'boot'
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
    sp.run([b/'bin/kun','bootstrap',out],cwd=wd,env=env,check=True,timeout=240,capture_output=True)
    variants=['previous_native','current_native','previous_installed','current_installed']
    sequence=[variants[i:]+variants[:i] for i in [0,2,3,1]]
    result={}
    for name in ['examples/add.kun','examples/egraph.kun','src/kun-chn3.kun','src/kun-egraph.kun']:
        source=b/name
        timings={k:[] for k in variants}
        checks={}
        for batch in sequence:
            for tag in batch:
                opts=dict(env)
                tool=b if tag.startswith('previous') else p
                if tag=='previous_native':opts['KUN_BOOTSTRAP_ROOT']=str(out/'stage2')
                if tag=='current_native':tool=n
                args=[tool/'bin/kun','build','--bootstrap','--force',source,wd/'program']
                start=time.perf_counter_ns()
                r=sp.run(args,cwd=wd,env=opts,capture_output=True,timeout=75)
                timings[tag].append(time.perf_counter_ns()-start)
                assert r.returncode==0,r.stderr[-600:]
                digest=hashlib.sha256((wd/'program').read_bytes()).hexdigest()
                assert checks.setdefault(tag,digest)==digest
        for version in ('previous','current'):
            assert checks[version+'_native']==checks[version+'_installed'],(name,version)
        med={k:statistics.median(t)/1e6 for k,t in timings.items()}
        result[name]=dict(raw=timings,median_ms=med,hashes=checks)
        print(name,med,flush=True)
    (root/'native-build-times.json').write_text(json.dumps(dict(cpu=cpu,order=sequence,results=result),indent=2)+'\n')
