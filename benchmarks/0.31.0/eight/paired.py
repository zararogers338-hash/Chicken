"""Head-to-head checks. Same source, processor, process boundaries and validation."""
import os,sys,time,tempfile,statistics,hashlib,json,math,re,subprocess as sp
from pathlib import Path
d=Path(__file__).resolve().parent
old=Path(os.environ.get('OLD') or d.parents[3]/'Kun-Chicken-0.30.0').resolve()
new=Path(os.environ.get('KUN_ROOT',d.parents[2])).resolve()
cpu=int(os.getenv('CPU','4'))
os.sched_setaffinity(0,{cpu})
cases=[
('plb','lru',3000000),('plb','merkletrees',15),
('game/regex','regex',250000),('kostya/extra','json',65536),
('plb2','matmul',1500),('plb2','sudoku',1),('plb2','bedcov',100000),
('game','pidigits',8000),('game','spectral-norm',2000),('game','nbody',5000000),
('game','binarytrees',15),('game','fasta',2500000),
('game','mandelbrot',1000),('game','fannkuch-redux',10),
('game/text-output','fasta',250000),('speed','leibniz',100000000),
('kostya','fresh',512),('kostya','bench.b',0)]
result={'cpu':cpu,'cases':{}}
for folder,n,size in cases:
    label=folder+'/'+n
    binary='brainfuck' if n=='bench.b' else n
    src=(d/folder/(binary+'.kun')).read_text().replace('@N@',str(size))
    packet=(d/folder/n).read_bytes() if n=='bench.b' else b''
    with tempfile.TemporaryDirectory() as td:
        w=Path(td);source=w/'test.kun'
        source.write_text(src)
        args=[]
        if n=='lru':args=['1000',str(size)]
        if n=='merkletrees':args=[str(size)]
        if n=='matmul':packet=size.to_bytes(2,'big')
        if n=='bedcov':packet=size.to_bytes(4,'big')
        if n=='sudoku':packet=bytes([size])+bytes(map(int,''.join((d/'plb2/hard20.txt').read_text().split())))
        if n=='regex':
            fasta=(d/'game/fasta.c').read_text().replace('@N@',str(size))
            sp.run(['gcc','-O3','-x','c','-','-o',w/'gen'],input=fasta.encode(),check=True)
            with (w/'in.fa').open('wb') as out:sp.run([w/'gen'],stdout=out,check=True)
            args=['in.fa']
        if n=='json':
            sp.run([sys.executable,'-I','-B',d/'kostya/extra/generate.py',w/'coords.json',str(size)],check=True,stdout=sp.DEVNULL)
        logs={};samples={'V30':[],'V31':[]}
        for k,path in [('V30',old),('V31',new)]:
            x=sp.run([path/'bin/kun','build','--b29','--force','--opt-stats',source,w/k],capture_output=True,check=True,cwd=w)
            logs[k]=x.stderr.decode()
            assert ('0.'+k[1:]+'.0\n') in logs[k]
        answer=None
        for order in ['V30 V31','V31 V30','V31 V30','V30 V31']:
            for k in order.split():
                t=time.perf_counter_ns()
                out=sp.run([w/k,*args],cwd=w,capture_output=True,input=packet,check=True,timeout=100)
                elapsed=time.perf_counter_ns()-t
                assert not out.stderr
                samples[k].append(elapsed)
                if answer is None:answer=out.stdout
                assert out.stdout==answer,label
        med={k:statistics.median(ts)/1e6 for k,ts in samples.items()}
        print(label,size,med,med['V30']/med['V31'],flush=True)
        result['cases'][label]=dict(n=size,elapsed_ns=samples,median_ms=med,logs=logs,
            source_sha256=hashlib.sha256(src.encode()).hexdigest(),output_sha256=hashlib.sha256(answer).hexdigest())
        (d/'paired.json').write_text(json.dumps(result,indent=2,ensure_ascii=False))
