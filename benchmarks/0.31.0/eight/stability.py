"""Targeted same-scale follow-up of remaining cross-run slowdowns."""
import hashlib, subprocess as sp, os, tempfile, statistics, json, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
r=Path(__file__).resolve().parent
old=Path(os.getenv('OLD') or r.parents[3]/'Kun-Chicken-0.30.0')
new=Path(os.getenv('KUN_ROOT') or r.parents[2])
groups={0:[("plb/http-server",3000)],1:[("plb/secp256k1",2000)],
 2:[("kostya/brainfuck","mandel.b")],3:[("plb2/nqueen",15)],
 4:[("julia/recursion_fibonacci",20)]}
cpus=list(map(int,os.environ.get('STABILITY_CPUS','4 16 28 24 6').split()))
assert len(cpus)==len(groups) and len(set(cpus))==len(cpus)
def measure(i):
    os.sched_setaffinity(0,{cpus[i]})
    rows=[]
    for name,n in groups[i]:
        args=[str(n)] if name.startswith('plb/') else []
        packet=n.to_bytes(2,'big') if name=='julia/matrix_multiply' else b''
        if name=='kostya/brainfuck':packet=(r/'kostya'/n).read_bytes()
        if name=='plb2/nqueen':packet=bytes([n])
        if name=='julia/recursion_fibonacci':packet=bytes([20])*1000
        null=name=='julia/print_to_file'
        with tempfile.TemporaryDirectory() as tmp:
            w=Path(tmp)
            src=w/'unit.kun'
            src.write_text((r/(name+'.kun')).read_text().replace('@N@',str(n)))
            for label,path in [('V30',old),('V31',new)]:
                build=sp.run([path/'bin/kun','build','--b29','--force','--opt-stats',src,w/label],capture_output=True,cwd=w)
                assert build.returncode==0 and ('0.'+label[1:]+'.0\n').encode() in build.stderr,(name,build.stderr[-520:])
            out=w/'out'
            def run(k,skip):
                with open(os.devnull if skip else out,'wb') as stream:
                    begin=time.perf_counter_ns()
                    sp.run([w/k,*args],input=packet,stdout=stream,stderr=sp.PIPE,cwd=w,timeout=120,check=True)
                    return time.perf_counter_ns()-begin
            samples={'V30':[],'V31':[]}
            answer=None
            for pair in [('V30','V31'),('V31','V30'),('V31','V30'),('V30','V31')]*2:
                for k in pair:
                    samples[k].append(run(k,null))
                    if null:run(k,False)
                    digest=hashlib.sha256(out.read_bytes()).hexdigest()
                    if answer is None:answer=digest
                    assert answer==digest,name
            med={k:statistics.median(x)/1e6 for k,x in samples.items()}
            rows.append(dict(name=name,scale=str(n),cpu=cpus[i],paired_wins=sum(a>b for a,b in zip(samples["V30"],samples["V31"])),output_sha256=answer,elapsed_ns=samples,median_ms=med,factor=med['V30']/med['V31']))
            print(name,n,med,flush=True)
    return rows
with ThreadPoolExecutor(len(cpus)) as pool:
    groups_all=[item for g in pool.map(measure,groups) for item in g]
(r/'stability.json').write_text(json.dumps(groups_all,indent=2)+'\n')
