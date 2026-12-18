#!/usr/bin/env python3
"""PLB2 one-shot elapsed times, CPU affinity inherited by all child processes."""
import os,json,subprocess,time,statistics,sys,shutil,tempfile,math
import verify
from pathlib import Path
ROOT=Path(__file__).resolve().parent
workdir=tempfile.TemporaryDirectory()
WORK=Path(workdir.name)
KUN=os.getenv('KUN') or shutil.which('kun')
NODE=os.getenv('NODE') or shutil.which('node')
os.sched_setaffinity(0,{int(os.environ.get('CPU','10'))})
os.environ['KUN_CACHE_DIR']=str(WORK/'cache')
LANGS=['kun','v8','c']
def run(task,lang,n,times=3):
    target = WORK/f'{task}.{lang}'
    if lang=='kun':
        if target.exists(): target.unlink()
        build=[KUN,'build','--b29','--opt-stats',str(ROOT/(task+'.kun')),str(target)]
        data=n.to_bytes(1,'big') if task=='nqueen' else b''
        cmd=[str(target)]
    elif lang=='v8':
        build=None
        data=b''
        cmd=[NODE,str(ROOT/(task+'.js')),str(n)]
    else:
        build=['gcc','-O3','-march=native','-ffp-contract=off',str(ROOT/(task+'.c')),'-lm','-o',str(target)]
        data=b''
        cmd=[str(target),str(n)]
    if build:
        result=subprocess.run(build,capture_output=True,text=True)
        if lang=='kun' or result.stderr:(ROOT/f'{task}.{lang}.build.txt').write_text(result.stdout+result.stderr)
        if result.returncode: raise SystemExit(result.stderr)
    if task=='matmul': data=n.to_bytes(2,'big')
    if task=='sudoku': data=bytes([n])+bytes(map(int,''.join((ROOT/'hard20.txt').read_text().split())))
    if task=='bedcov': data=n.to_bytes(4,'big')
    for trial in range(times):
        start=time.perf_counter_ns()
        out=subprocess.run(cmd,input=data,capture_output=True,timeout=260)
        elapsed=(time.perf_counter_ns()-start)/1e6
        row=dict(task=task,lang=lang,n=n,trial=trial+1,elapsed_ms=elapsed,stdout=out.stdout.decode(),stderr=out.stderr.decode(),rc=out.returncode)
        with open(ROOT/'raw.jsonl','a') as stream:print(json.dumps(row),file=stream)
        print(task,lang,n,trial+1,elapsed,out.stdout[:80],out.stderr[:100],flush=True)
        if out.returncode: break

CASES={
 'nqueen':(15,'15 queens','full','原规模位掩码逐行回溯，Kun 用 5 位一组的查表模拟按位或'),
 'matmul':(1500,'1,500×1,500','adapted','原规模，250×250 块流式生成，完整 33.75 亿次乘加，核验中心及全矩阵和'),
 'sudoku':(200,'20 puzzles × 200','adapted','原 hard20 共 4,000 局，稀疏精确覆盖求解，解摘要取代打印每局'),
 'bedcov':(1000000,'1,000,000 × 2 intervals','adapted','区间数量和分布保持原规模，按坐标分六区构建隐式树，累计覆盖量 8,195,494,005')
}
def summarize():
    oracle=verify.oracle()
    rows=[]
    samples=[json.loads(s) for s in (ROOT/'raw.jsonl').read_text().splitlines()]
    assert len(samples)==36, len(samples)
    for task,(n,scale,kind,note) in CASES.items():
        row=dict(name=task,scale=scale,kind=kind,verified=True,note=note,rounds=3)
        for lang in LANGS:
            records=[s for s in samples if s['task']==task and s['lang']==lang and s['n']==n]
            assert sorted(s['trial'] for s in records)==[1,2,3],(task,lang)
            for s in records:
                assert not s['rc'] and not s['stderr'],s
                out=list(map(float if task=='matmul' else int,s['stdout'].split()))
                expected=oracle[task]
                assert len(out)==len(expected)
                if task=='matmul':
                    assert all(math.isclose(x,y,rel_tol=1e-12,abs_tol=1e-12) for x,y in zip(out,expected))
                else:assert out==expected,(task,lang,out,expected)
            row[lang+'_ms']=statistics.median(s['elapsed_ms'] for s in records)
        rows.append(row)
        print(row)
    (ROOT/'oracle.json').write_text(json.dumps(oracle,indent=2)+'\n')
    (ROOT/'results.json').write_text(json.dumps(rows,indent=2,ensure_ascii=False)+'\n')
if __name__=='__main__':
    if sys.argv[1:]==['--check-only']:summarize()
    elif len(sys.argv)>1:raise SystemExit("usage: python3 run.py [--check-only]")
    else:
        (ROOT/'raw.jsonl').write_text('')
        for task in CASES:
            for lang in LANGS:run(task,lang,CASES[task][0])
        summarize()
