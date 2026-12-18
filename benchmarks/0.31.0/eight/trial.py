"""Linux x86-64, launch fresh processes in rotating order on one CPU."""
from pathlib import Path
import subprocess as sp, time, os, json, tempfile, re, hashlib, statistics, sys, math, shutil
R=Path(__file__).resolve().parent
P=Path(os.getenv('KUN_ROOT',os.getenv('P',str(R.parents[2]))))
NODE=shutil.which('node')
env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_B29_','KUN_NATIVE','KUN_KFC'))}
def build(folder,name,params,work,flags=()):
    if name=='reverse-complement':shutil.copyfile(os.environ['SEEK8_PATH'],work/'offset.so')
    tag=name+'-'+'-'.join(map(str,params.values()))
    for ext in ['kun','c','cjs']:
        s=(folder/(name+'.'+ext)).read_text()
        for k,v in params.items():s=s.replace('@'+k+'@',str(v))
        (work/(tag+'.'+ext)).write_text(s)
    exe=work/tag
    kun=sp.run([P/'bin/kun','build','--b29','--force','--opt-stats',work/(tag+'.kun'),exe],env=dict(env,KUN_NATIVE_PASSES='required',KUN_PASS_TRACE='1'),cwd=work,capture_output=True)
    if kun.returncode:raise RuntimeError(kun.stderr.decode()[-1200:])
    sp.run(['gcc','-O3','-march=native','-ffp-contract=off',work/(tag+'.c'),'-o',str(exe)+'.exe','-lm',*flags],cwd=work,check=True)
    return {'kun':[str(exe)],'v8':[NODE,str(exe)+'.cjs'],'c':[str(exe)+'.exe']},kun.stderr.decode()
def measure(cmd,work,src=None,timeout=1500):
    stat=work/'rss'
    output=work/'out'
    with open(src or '/dev/null','rb') as inp,output.open('wb') as out:
        t=time.perf_counter_ns()
        proc=sp.run(['/usr/bin/time','-o',stat,'-f','%M',*cmd],cwd=work,stdin=inp,stdout=out,stderr=sp.PIPE,env=env,timeout=timeout)
        dt=time.perf_counter_ns()-t
    b=output.read_bytes()
    if proc.returncode:raise RuntimeError((cmd,proc.returncode,proc.stderr[-480:],b[:120]))
    return dict(elapsed_ns=dt,peak_kib=int(stat.read_text()),length=len(b),sha256=hashlib.sha256(b).hexdigest(),head=b[:190].decode('ascii','replace')),b
def execute(suite,name,scale,params=None,rounds=3,src=None,kind='full',note='',check=None,flags=(),id=None,cpu=6):
    os.sched_setaffinity(0,{cpu})
    folder=R/suite
    (folder/'raw').mkdir(exist_ok=True)
    file=folder/'raw'/((id or name)+'.json')
    with tempfile.TemporaryDirectory() as tmp:
        w=Path(tmp)
        cmds,log=build(folder,name,params or {},w,flags)
        keys=list(cmds)
        obs={k:[] for k in keys}
        records=[]
        for i in range(rounds):
            answers={}
            for k in keys[i%3:]+keys[:i%3]:
                datum,b=measure(cmds[k],w,src)
                answers[k]=b
                obs[k].append(datum);records.append(k)
                print(name,scale,i,k,round(datum['elapsed_ns']/1e6,3),len(b),repr(b[:40]),flush=True)
            if check:check(answers)
            else:assert len(set(answers.values()))==1,[b[:180] for b in answers.values()]
        row=dict(name=name,scale=str(scale),kind=kind,verified=True,note=note,rounds=rounds)
        for k in keys:
            row[k+'_ms']=statistics.median(x['elapsed_ns']/1e6 for x in obs[k])
            row[k+'_kib']=statistics.median(x['peak_kib'] for x in obs[k])
        info=dict(row=row,cpu=cpu,order=records,raw=obs,params=params,compile_log=log,
            version=sp.check_output([P/'bin/kun','--version'],text=True).strip(),
            inputs={str(x.name):hashlib.sha256(x.read_bytes()).hexdigest() for x in w.iterdir() if x.suffix in ('.kun','.c','.cjs')},
            native={k:hashlib.sha256(Path(cmds[k][0]).read_bytes()).hexdigest() for k in ('kun','c')})
        assert '0.31.0 ' in info['version']
        file.write_text(json.dumps(info,indent=2,ensure_ascii=False))
        return row
def save(folder,rows):
    (R/folder/'results.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2))
