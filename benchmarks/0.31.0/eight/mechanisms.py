"""Separate mechanism checks. They do not contribute to any ranking."""
import os, subprocess as sp, time, hashlib, sys, json, statistics, tempfile
from pathlib import Path
root=Path(__file__).resolve().parent
new=Path(os.environ.get('KUN_ROOT',root.parents[2]))
cap=int(os.getenv('CPU','6'))
os.sched_setaffinity(0,{cap})
results={}
cases=[('game/binarytrees',15,'RECORD_PLAN'),('plb/lru',1000000,'ACCESSORS'),('game/regex/regex',250000,'VALUES'),('game/pidigits',8000,'NUMERIC'),('game/text-output/fasta',250000,'BUILTINS'),
       ('game/fannkuch-redux',9,'NUMERIC'),('speed/leibniz',100000000,'NUMERIC')]
for name,n,toggle in cases:
    src=(root/(name+'.kun')).read_text().replace('@N@',str(n))
    with tempfile.TemporaryDirectory() as tmp:
        w=Path(tmp)
        f=w/'unit.kun';f.write_text(src)
        logs={}
        obs={'on':[],'off':[]}
        key='KUN_RECORD_PLAN' if toggle=='RECORD_PLAN' else 'KUN_B29_'+toggle
        args=[]
        if name=='plb/lru':args=['1000',str(n)]
        if name=='game/regex/regex':
            fasta=(root/'game/fasta.c').read_text().replace('@N@',str(n))
            sp.run(['gcc','-O3','-x','c','-','-o',w/'gen'],input=fasta.encode(),check=True)
            with (w/'in.fa').open('wb') as h:sp.run([w/'gen'],stdout=h,check=True)
            args=['in.fa']
        for k in obs:
            env={k:v for k,v in os.environ.items() if not k.startswith('KUN_B29_')}
            if k=='off':env[key]='off'
            logs[k]=sp.run([new/'bin/kun','build','--b29','--opt-stats',f,w/k],env=env,cwd=w,capture_output=True,check=True).stderr.decode()
        output=None
        for seq in ['on off','off on','off on','on off']:
            for k in seq.split():
                t=time.perf_counter_ns()
                answer=sp.check_output([w/k,*args],cwd=w,timeout=60)
                obs[k].append(time.perf_counter_ns()-t)
                if output is None:output=answer
                assert output==answer
        med={k:statistics.median(v)*1e-6 for k,v in obs.items()}
        print(name,med,flush=True)
        results[name]=dict(cpu=cap,size=n,option=key,elapsed_ns=obs,medians_ms=med,compile=logs,output=hashlib.sha256(output).hexdigest())
(root/'mechanisms.json').write_text(json.dumps(results,indent=2,ensure_ascii=False))
