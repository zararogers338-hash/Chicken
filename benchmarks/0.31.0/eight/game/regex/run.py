#!/usr/bin/env python3
"""Full-input regex-redux measurements for PLB and Benchmarks Game."""
import os, sys, hashlib, json, statistics, time, subprocess
from pathlib import Path

root=Path(__file__).resolve().parent
samples=[250000,2500000,5000000]
if len(sys.argv)>1:samples=list(map(int,sys.argv[1:]))
base=Path(os.environ['DNA']).resolve()
os.chdir(root)
work=Path(os.environ.get("TMPDIR","/tmp"))/"game-regex"
work.mkdir(parents=True,exist_ok=True)
os.environ['KUN_CACHE_DIR']=str(work/'cache')
cpu=int(os.environ.get("CPU",14))
os.sched_setaffinity(0,{cpu})
raw=Path("raw")
raw.mkdir(exist_ok=True)
for label,cmd in [
    ('kun',[os.environ.get('KUN','kun'),'build','--force','--b29','--opt-stats','regex.kun',work/'kun-re']),
    ('c',['gcc','-O3','-march=native','-ffp-contract=off','regex.c','-lpcre2-8','-o',work/'c-re'])]:
    proc=subprocess.run(cmd,capture_output=True)
    (raw/f'{label}.build.txt').write_bytes(proc.stdout+proc.stderr)
    if proc.returncode:raise SystemExit(proc.stderr)
commands={'kun':[work/'kun-re'],'v8':[os.environ.get('NODE','node'),'regex.cjs'],'c':[work/'c-re']}
rounds=int(os.environ.get("ROUNDS",3))
results=[]
for n in samples:
    path=base/f'{n}.fa'
    checksum=hashlib.sha256(path.read_bytes()).hexdigest()
    trials=[]
    for i in range(rounds):
        for j in range(3):
            lang=list(commands)[(i+j)%3]
            start=time.perf_counter_ns()
            proc=subprocess.run([*commands[lang],path],capture_output=True,timeout=300)
            ms=(time.perf_counter_ns()-start)/1e6
            item=dict(lang=lang,round=i+1,cpu=cpu,ms=ms,rc=proc.returncode,stdout=proc.stdout.decode(),stderr=proc.stderr.decode(),input_sha256=checksum)
            trials.append(item)
            (raw/f'{n}.json').write_text(json.dumps(trials,indent=2)+'\n')
            print(n,i+1,lang,round(ms,3),proc.stdout[-32:],flush=True)
            assert not proc.returncode and not proc.stderr and proc.stdout
            assert item['stdout']==trials[0]['stdout']
            assert list(map(int,proc.stdout.splitlines()[-3:-1]))==[path.stat().st_size,10*n]
    times={l+'_ms':statistics.median(r['ms'] for r in trials if r['lang']==l) for l in commands}
    results.append(dict(name='regex-redux',scale=str(n),kind='full',**times,verified=True,
        note='完整 FASTA。Kun 分块调用 std.regex，V8 整体使用 RegExp，C 整体使用 PCRE2 JIT。对照 9 个计数和 3 个长度。'))
    Path('results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n')
