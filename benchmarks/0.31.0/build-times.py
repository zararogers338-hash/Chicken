"""Fresh builds with rotating order. All measurements are additional, not scored."""
from pathlib import Path
import os,subprocess as sp,json,time,statistics,hashlib,tempfile
base=Path(__file__).resolve().parent
root=Path(os.environ.get("KUN_ROOT") or base.parents[1]).resolve()
prior=Path(os.environ.get("OLD") or root.parent/'Kun-Chicken-0.30.0').resolve()
cpu=int(os.getenv("CPU","22"))
os.sched_setaffinity(0,{cpu})
native=Path(os.environ.get('NATIVE') or root.parent/'Kun-Chicken-0.31.0-native').resolve()
config=['v030','reference','v031','bootstrap','single','boot030']
order=[config[n:]+config[:n] for n in [0,3,1,4,2,5]]
results={}
for tag,unit in [('old','examples/add.kun'),('old','examples/egraph.kun'),('old','src/kun-egraph.kun'),('old','src/kun-chn3.kun'),('new','src/kun-chn3.kun'),('new','src/kun-egraph.kun')]:
    source=(prior if tag=='old' else root)/unit
    with tempfile.TemporaryDirectory() as td:
        w=Path(td)
        samples={x:[] for x in config}
        hashes={};output=None
        for row in order:
            for k in row:
                env={key:v for key,v in os.environ.items() if not key.startswith(('EGG_','CHICKEN_','KUN_'))}
                env['KUN_CACHE_DIR']=str(w/'cache')
                env['KUN_NATIVE_PASSES']='off' if k=='reference' else 'required'
                compiler=prior if k in ('v030','boot030') else root
                if k=='bootstrap':compiler=native
                if k=='single':env['KUN_PASS_IPC']='off'
                mode='--bootstrap' if k=='boot030' else '--b29'
                command=[compiler/'bin/kun','build','--force',mode,source,w/'unit']
                start=time.perf_counter_ns()
                run=sp.run(command,cwd=w,env=env,check=False,capture_output=True,timeout=90)
                elapsed=time.perf_counter_ns()-start
                assert run.returncode==0,(unit,k,run.stderr[-460:])
                samples[k].append(elapsed)
                digest=hashlib.sha256((w/'unit').read_bytes()).hexdigest()
                assert hashes.setdefault(k,digest)==digest
                packet=b''
                if unit=='src/kun-egraph.kun':packet=b'128 11 2 0 0 99999 1 7 3 1 3 5 1 7 2 0 0 99999 3 1 5 5 3\n'
                if unit=='src/kun-chn3.kun':packet=b'CHV1\x25\0\0\0\0'
                out=sp.check_output([w/'unit'],input=packet,timeout=30,cwd=w)
                if output is None:output=out
                assert output==out and output,(unit,k)
        med={k:statistics.median(v)/1e6 for k,v in samples.items()}
        results[tag+'/'+unit]=dict(input_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),samples_ns=samples,median_ms=med,outputs_equal=True,images=hashes,output_sha256=hashlib.sha256(output).hexdigest())
        print(tag,unit,med,flush=True)
(base/'build-times.json').write_text(json.dumps(dict(cpu=cpu,order=order,results=results),indent=2)+'\n')
