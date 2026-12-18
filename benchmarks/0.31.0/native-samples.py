"""Matched reduced workloads for comparing the two native code generators."""
from pathlib import Path
import os,sys,tempfile,subprocess as sp,json,statistics,hashlib,time
root=Path(__file__).resolve().parent
p=Path(os.getenv('KUN_ROOT') or root.parents[1])
b=Path(os.getenv('OLD') or p.parent/'Kun-Chicken-0.30.0')
n=Path(os.getenv('NATIVE') or p.parent/'Kun-Chicken-0.31.0-native')
os.environ['KUN_ROOT']=str(p)
cpu=int(os.getenv('CPU','8'))
os.sched_setaffinity(0,{cpu})
suite=Path(os.environ.get('SUITE') or root/'eight')
sys.path.insert(0,str(suite))
from trial import build
rows=[]
for name,size in [('binarytrees',12),('fannkuch-redux',9),('fasta',250000),('mandelbrot',256),('nbody',50000),('spectral-norm',450)]:
    with tempfile.TemporaryDirectory() as tmp:
        w=Path(tmp)
        commands,_=build(suite/'game',name,dict(N=size),w)
        src=w/(name+'-'+str(size)+'.kun')
        assert src.exists()
        for k,tool,flag in [('old',b,'--bootstrap'),('native',n,'--b29')]:
            run=sp.run([tool/'bin/kun','build','--force',flag,src,w/k],capture_output=True,cwd=w,env=dict(os.environ,KUN_PASS_TRACE='1'))
            assert run.returncode==0,(name,k,run.stderr[-460:])
            if k=='native':assert b'Kun CHN3 SSA' in run.stderr,run.stderr[:250]
            commands[k]=[w/k]
        samples={k:[] for k in commands};reference=None;checksums={}
        keys=list(commands)
        for i in range(len(keys)):
            for k in keys[i:]+keys[:i]:
                with (w/'stdout').open('wb') as out:
                    t=time.perf_counter_ns()
                    run=sp.run(commands[k],cwd=w,stdout=out,stderr=sp.PIPE,timeout=75,check=True)
                    samples[k].append(time.perf_counter_ns()-t)
                data=(w/'stdout').read_bytes()
                if reference is None:reference=data
                if name in ('nbody','spectral-norm'):
                    a=list(map(float,reference.split()));x=list(map(float,data.split()))
                    assert len(a)==len(x) and all(abs(v-u)<5e-9 for v,u in zip(a,x))
                else:assert data==reference,(name,k,len(data),len(reference))
                assert data
                digest=hashlib.sha256(data).hexdigest()
                assert checksums.setdefault(k,digest)==digest
        med={k:statistics.median(v)/1e6 for k,v in samples.items()}
        rows.append(dict(cpu=cpu,name=name,size=size,median_ms=med,elapsed_ns=samples,hashes=checksums,order=keys))
        print(name,med,flush=True)
(root/'native-samples.json').write_text(json.dumps(rows,indent=2)+'\n')
