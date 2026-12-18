"""Same source, rotating process order. Not part of the 81 scores."""
from pathlib import Path
import os,sys,time,tempfile,json,hashlib,statistics,subprocess as sp
root=Path(__file__).resolve().parent
old=Path(os.environ.get('OLD') or root.parents[3]/'Kun-Chicken-0.30.0')
new=Path(os.environ.get('KUN_ROOT') or root.parents[2])
cpu=int(os.getenv('CPU','6'));os.sched_setaffinity(0,{cpu})
checks=[
    ('JIT shared locals',new/'examples/jit2918.kun',0,0,'KUN_B29_TIER'),
    ('interfaces',root/'probes/dispatch2916.kun',0,0,'KUN_B29_TIER'),
    ('array calls',root/'awfy/kun/Permute.kun',60,0,'KUN_HOT_ARRAYS'),
    ('linked lists',root/'awfy/kun/List.kun',80,0,'KUN_HOT_ARRAYS'),
    ('trees',root/'game/binarytrees.kun',15,0,'KUN_SCOPED_RECORDS'),
    ('spectral',root/'game/spectral-norm.kun',2000,0,'KUN_B29_TIERS'),
    ('FASTA',root/'game/fasta.kun',2500000,0,'KUN_B29_TIERS')]
report={}
for name,source,n,unused,feature in checks:
    with tempfile.TemporaryDirectory() as td:
        w=Path(td)
        unit=w/'unit.kun'
        unit.write_text(source.read_text().replace('@N@',str(n)).replace('i<5000 {','i<1000000 {') if name=='JIT shared locals' else source.read_text().replace('@N@',str(n)))
        packet=b''
        if source.parent.name=='kun':
            unit.write_text(unit.read_text()+'\n'+(root/'awfy/main.inc').read_text())
            packet=bytes((n,0,1,0))
        samples={k:[] for k in ('V30','off','V31')}
        details={}
        for k in samples:
            env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
            env['KUN_CACHE_DIR']=str(w/'cache')
            if k=='off':env[feature]='off'
            compiler=old if k=='V30' else new
            x=sp.run([compiler/'bin/kun','build','--b29','--opt-stats','--force',unit,w/k],env=env,
                     capture_output=True,check=True,timeout=80,cwd=w)
            details[k]=x.stderr.decode()
        h=None
        orders=['V30 off V31','V31 V30 off','off V31 V30','off V30 V31','V31 off V30','V30 V31 off']
        for order in orders:
            for k in order.split():
                run_env={key:value for key,value in os.environ.items() if not key.startswith(('KUN_','EGG_','CHICKEN_'))}
                if k=='off' and feature=='KUN_B29_TIERS':run_env[feature]='off'
                with (w/'out').open('wb') as f:
                    t=time.perf_counter_ns()
                    sp.run([w/k],cwd=w,input=packet,env=run_env,stderr=sp.PIPE,stdout=f,check=True,timeout=90)
                    samples[k].append(time.perf_counter_ns()-t)
                o=(w/'out').read_bytes()
                if name=='interfaces':assert o==b'1500001500000\n'
                if name=='output':assert o==b''.join(f'{i} {i+1}\n'.encode() for i in range(1,100001))
                assert o
                sha=hashlib.sha256(o).hexdigest()
                if h is None:h=sha
                assert h==sha,(name,k,h,sha)
        ms={k:statistics.median(v)/1e6 for k,v in samples.items()}
        report[name]=dict(input=source.name,scale=n,feature=feature,std_sha256=h,cpu=cpu,
                          build=details,ns=samples,median_ms=ms,order=orders)
        print(name,ms,flush=True)
        (root/'features.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
