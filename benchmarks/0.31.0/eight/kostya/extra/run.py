#!/usr/bin/env python3
"""Compare complete kostya inputs; report wall time and peak process RSS."""
import hashlib, json, math, os, platform, shutil, statistics, subprocess as sp, tempfile, time
from pathlib import Path
from generate import generate
BASE=Path(__file__).resolve().parent
KUN=os.getenv("KUN") or shutil.which("kun")
NODE=os.getenv("NODE") or shutil.which("node")
CPU=int(os.getenv("CPU","10"))
ROUNDS=3
def reference(limit, prefix):
    # Eratosthenes and a direct decimal scan, independent of Atkin and the trie.
    valid=bytearray([1])*(limit+1)
    valid[0:2]=bytes(2)
    for p in range(2,math.isqrt(limit)+1):
        if valid[p]:
            k=p*p
            valid[k::p]=bytes((limit-k)//p+1)
    return [sum(valid)]+[n for n,b in enumerate(valid) if b and str(n).startswith(str(prefix))]
def run(name,work):
    isjson=name=='json'
    exe=work/(name+'.bin')
    commands={'kun':[str(exe)],'v8':[NODE,str(BASE/(name+'.js'))],'c':[str(work/(name+'.c.bin'))]}
    builds=[
        [KUN,'build','--b29','--opt-stats',str(BASE/(name+'.kun')),str(exe)],
        ['gcc','-O3','-march=native','-ffp-contract=off',str(BASE/(name+'.c')),'-o',commands['c'][0],'-lm']
    ]
    if isjson:builds[1].append('-l:libjson-c.so.5')
    logs=[]
    for cmd in builds:
        r=sp.run(cmd,cwd=work,capture_output=True,text=True)
        logs.append(r.stdout+r.stderr)
        if r.returncode:raise RuntimeError(logs[-1][-900:])
    if isjson:
        path=work/'coords.json'
        for keys in ('"x":2.0,"y":0.5','"y":0.5,"x":2.0'):
            path.write_text('{"coordinates":[{'+keys+',"z":0.25}]}')
            for cmd in commands.values():
                out=sp.check_output(cmd,cwd=work)
                assert list(map(float,out.split()))==[1.0,2.0,0.5,0.25]
        ref=generate(path)
        ref['python']=platform.python_version()
    else: ref=reference(100,2)+reference(5000000,32338)
    samples=[]
    order=list(commands)
    for i in range(ROUNDS):
        for lang in order[i:]+order[:i]:
            rss=work/'rss'
            cmd=['/usr/bin/time','-o',str(rss),'-f','%M']+commands[lang]
            t=time.perf_counter_ns()
            p=sp.run(cmd,stdin=sp.DEVNULL,cwd=work,capture_output=True,timeout=240)
            elapsed=(time.perf_counter_ns()-t)/1e6
            assert not p.returncode,(p.returncode,p.stdout,p.stderr[:500])
            if isjson:
                out=list(map(float,p.stdout.split()))
                assert len(out)==4 and out[0]==ref['n']
                assert all(math.isclose(x,y,rel_tol=1e-12,abs_tol=0) for x,y in zip(out[1:],ref['mean'])),(lang,out,ref)
            else: assert list(map(int,p.stdout.split()))==ref
            sample=dict(lang=lang,trial=i+1,elapsed_ms=elapsed,peak_kib=int(rss.read_text()),stdout=p.stdout.decode(),stderr=p.stderr.decode())
            print(name,lang,i+1,round(elapsed,4),sample['peak_kib'],flush=True)
            samples.append(sample)
    row=dict(name=name,scale='524,288 coordinates' if isjson else '5,000,000 / 32338',kind='adapted',verified=True,rounds=ROUNDS)
    row['note']=('同一份完整的嵌套 JSON，Kun 逐对象解析，V8 与 C/json-c 整体解析，逐项核对坐标均值。' if isjson else '完整 Atkin 筛和两位状态隐式十进制前缀树，埃氏筛复核总数及全部命中。')
    for lang in order:
        group=[s for s in samples if s['lang']==lang]
        row[lang+'_ms']=statistics.median(s['elapsed_ms'] for s in group)
        row[lang+'_kib']=statistics.median(s['peak_kib'] for s in group)
    data=dict(cpu=CPU,row=row,oracle=ref,build_log=logs,samples=samples)
    (BASE/(name+'.raw.json')).write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n')
    return row
def main():
    os.sched_setaffinity(0,{CPU})
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp)
        os.environ['KUN_CACHE_DIR']=str(work/'cache')
        rows=[run(name,work) for name in ('primes','json')]
        (BASE/'results.json').write_text(json.dumps(rows,indent=2,ensure_ascii=False)+'\n')
if __name__=='__main__':main()
