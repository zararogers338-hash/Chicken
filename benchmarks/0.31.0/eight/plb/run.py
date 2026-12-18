#!/usr/bin/env python3
"""One-shot wall clock. Build, verification and result formatting are outside the timer."""
import json, os, statistics, subprocess, hashlib, sys, time, shutil, decimal, math
from pathlib import Path

ROOT=Path(__file__).resolve().parent
os.chdir(ROOT)
D=Path(os.environ.get("TMPDIR","/tmp"))/"plb-build"
D.mkdir(parents=True,exist_ok=True)
Path("raw").mkdir(exist_ok=True)
KUN=os.environ.get("KUN","kun")
NODE=os.environ.get("NODE","node")
os.environ["KUN_CACHE_DIR"]=str(D/"cache")
os.sched_setaffinity(0,{int(os.environ.get("CPU","14"))})
spec=json.loads(Path("cases.json").read_text()) if Path("cases.json").exists() else []
runs=int(os.environ.get("ROUNDS","3"))
flags=['-O3','-march=native','-ffp-contract=off']
def build(name):
    extra={'json-serde':['-l:libjson-c.so.5'],'http-server':['-l:libjson-c.so.5'],'secp256k1':['-lcrypto']}.get(name,[])
    for lang,cmd in [
        ("kun",[KUN,'build','--force','--b29','--opt-stats',name+'.kun',D/name]),
        ("c",['gcc',*flags,name+'.c','-o',D/(name+'.out'),*extra,'-lm'])]:
        r=subprocess.run(cmd,capture_output=True)
        (Path('raw')/(name+'.'+lang+'.build.txt')).write_bytes(r.stdout+r.stderr)
        if r.returncode:raise RuntimeError((r.stdout+r.stderr).decode())
def rawpath(name,args):
    return Path('raw')/(name+'-'+'-'.join(args)+'.json')
def bench(name,args,oracle):
    commands={"kun":[D/name],"v8":[NODE,name+".js"],"c":[D/(name+".out")]}
    rows=[]
    previous=None
    for i in range(runs):
        for j in range(3):
            lang=list(commands)[(i+j)%3]
            start=time.perf_counter_ns()
            r=subprocess.run(commands[lang]+args,capture_output=True,timeout=150)
            ms=(time.perf_counter_ns()-start)*1e-6
            data=r.stdout
            sha=hashlib.sha256(data).hexdigest()
            row=dict(lang=lang,round=i+1,ms=ms,returncode=r.returncode,bytes=len(data),sha256=sha,first=data[:256].decode(),last=data[-100:].decode(),stderr=r.stderr.decode())
            print(name,*args,i+1,lang,round(ms,3),sha[:10],flush=True)
            rows.append(row)
            if r.returncode or not data or (previous is not None and previous!=sha) or (oracle and not oracle(data)):
                print(row,rows[0],flush=True)
                raise RuntimeError("result check failed")
            previous=sha
    rawpath(name,args).write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n')
def summary():
    out=[]
    for name,scale,kind,note in spec:
        path=rawpath(name,scale.split())
        if not path.exists():continue
        rows=json.loads(path.read_text())
        assert len(set(r["sha256"] for r in rows))==1 and all(r['returncode']==0 for r in rows)
        med={l+'_ms':statistics.median(r['ms'] for r in rows if r['lang']==l) for l in ('kun','v8','c')}
        out.append(dict(name=name,scale=scale,kind=kind,**med,verified=True,note=note))
    Path("standalone.json").write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
    # Preserve entries imported from ../game even when only these nine cases are rerun.
    if Path("results.json").exists():
        here={r[0] for r in spec}
        out.extend(r for r in json.loads(Path("results.json").read_text()) if r["name"] not in here)
    Path("results.json").write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
if __name__=='__main__':
    if sys.argv[1:2]==['--build']:
        for n in sys.argv[2:]:build(n)
    elif sys.argv[1:2]!=['--merge']:
        built=set()
        for name,scale,kind,note in spec:
            if sys.argv[1:] and name not in sys.argv[1:]:continue
            if name not in built:build(name);built.add(name)
            args=scale.split()
            oracle=None
            if name=='helloworld':oracle=lambda b:b==b'Hello world QwQ!\n'
            if name=='http-server':
                n=int(args[0])
                oracle=lambda b:int(b)==n*(n+1)//2
            if name=='edigits':
                n=int(args[0])
                def series(lo,hi):
                    if lo+1==hi:return 1,lo
                    mid=(lo+hi)//2
                    a,b=series(lo,mid)
                    c,d=series(mid,hi)
                    return a*d+c,b*d
                a,b=series(1,n//3+201)
                sys.set_int_max_str_digits(0)
                expected=str((b+a)*10**(n-1)//b)
                oracle=lambda b:b.decode().strip()==expected
            bench(name,args,oracle)
    if sys.argv[1:2]!=['--build']:summary()
