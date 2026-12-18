"""Same-core, alternating, paired Kun builds. No timing is read from the main run."""
from pathlib import Path
from datetime import datetime, timezone
from hashlib import sha256
import ast
import json
import os
import platform
import select
import statistics as st
import struct
import subprocess as sp
import tempfile
import time

HERE=Path(__file__).resolve().parent
SUITE=HERE.parent/'awfy'
CPU=int(os.environ.get('CPU','2'))
WARM=4
PAIRS=14
VERSIONS=('30','31')
ROOTS={v:Path(os.environ['P'+v]).resolve() for v in VERSIONS}
OLD=ROOTS['30']/'benchmarks/0.30.0/eight/awfy'
CLEAN={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
CLEAN.update(KUN_NATIVE_BACKEND='register',PYTHONDONTWRITEBYTECODE='1')
def digest(path):
    return sha256(path.read_bytes()).hexdigest()

def utc():
    return datetime.now(timezone.utc).isoformat()

def workload_spec():
    scripts=SUITE/'measure.py'
    assert digest(scripts)==digest(OLD/'measure.py')
    tree=ast.parse(scripts.read_text())
    expr=next(node.value for node in tree.body if isinstance(node,ast.Assign)
              and isinstance(node.targets[0],ast.Name) and node.targets[0].id=='spec')
    rows=ast.literal_eval(expr)
    assert len(rows)==14
    return rows

def manifest(v):
    root=ROOTS[v]
    f=root/f'benchmarks/0.{v}.0/compiler.sha256'
    sp.run(['sha256sum','--check','--quiet',f],check=True,cwd=root)
    return dict(sha256=digest(f),files=len(f.read_text().splitlines()))

def rap(work):
    if os.getenv('RAP_JSON'):
        path=Path(os.environ['RAP_JSON'])
    else:
        sp.run(['python3',SUITE/'prepare.py'],check=True,cwd=work,
               env=dict(CLEAN,TMPDIR=str(work)))
        path=work/'awfy/rap.json'
    assert digest(path)==(SUITE/'raw/input.sha256').read_text().split()[0]
    (work/'rap.json').write_bytes(path.read_bytes())
    return digest(path)

def build(work,name):
    code=SUITE/'kun'/(name+'.kun')
    assert digest(code)==digest(OLD/'kun'/code.name)
    src=code.read_bytes()
    if not any(line.startswith(b'fn main(') for line in src.splitlines()):
        assert digest(SUITE/'main.inc')==digest(OLD/'main.inc')
        src+=(SUITE/'main.inc').read_bytes()
    path=work/code.name
    path.write_bytes(src)
    binaries={}
    for v in VERSIONS:
        out=work/(name+v)
        p=sp.run([ROOTS[v]/'bin/kun','build','--b29','--opt-stats','--force',path,out],
                 cwd=work,capture_output=True,timeout=60,
                 env=dict(CLEAN,KUN_NATIVE_PASSES='required',KUN_PASS_TRACE='1',KUN_CACHE_DIR=str(work/('cache'+v))))
        if p.returncode or ('0.'+v+'.0').encode() not in p.stdout+p.stderr:
            raise ValueError((v,name,p.returncode,p.stderr[-1000:]))
        assert b'Graph.live native' in p.stderr and b'Flow.decode native' in p.stderr
        binaries[v]=digest(out)
    return dict(source_sha256=digest(code),compiled_source_sha256=digest(path),binaries=binaries)

def roundtrip(proc,packet,expected):
    start=time.perf_counter_ns()
    proc.stdin.write(packet)
    if not select.select([proc.stdout],[],[],40)[0]:
        raise TimeoutError('No response from benchmark')
    out=proc.stdout.readline()
    elapsed=time.perf_counter_ns()-start
    if out.strip()!=str(expected).encode():
        raise ValueError((expected,out,proc.poll()))
    return [elapsed,int(out)]

def compare(work,name,size,batch,signature,ordinal):
    packet=struct.pack('>BH',batch,size)
    record=[]
    procs={}
    try:
        for v in VERSIONS:
            procs[v]=sp.Popen(['taskset','-c',str(CPU),work/(name+v)],
                              cwd=work,env=CLEAN,bufsize=0,
                              stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.PIPE)
        for i in range(WARM+PAIRS):
            order=VERSIONS if (i+ordinal)%2==0 else VERSIONS[::-1]
            row={'order':list(order),'warmup':i<WARM}
            for v in order:
                row[v]=roundtrip(procs[v],packet,batch*signature)
                if i==0:
                    assert os.sched_getaffinity(procs[v].pid)=={CPU}
            record.append(row)
        for p in procs.values():
            p.stdin.write(b'\0')
            if p.wait(timeout=2) or p.stderr.read():
                raise ValueError('Unexpected benchmark exit')
    finally:
        for p in procs.values():
            if p.poll() is None:
                p.kill()
                p.wait()
    return dict(name=name,size=size,batch=batch,signature=signature,samples=record)

def summarize(raw):
    result=[]
    for entry in raw['workloads']:
        name,batch=entry['name'],entry['batch']
        samples=entry['samples']
        assert len(samples)==WARM+PAIRS
        for index,row in enumerate(samples):
            assert row['warmup']==(index<WARM)
            assert set(row['order'])==set(VERSIONS)
            for v in VERSIONS:
                assert row[v][0]>0 and row[v][1]==batch*entry['signature']
        tail=samples[WARM:]
        assert sum(x['order'][0]=='30' for x in tail)==PAIRS//2
        ms={v:st.median(row[v][0] for row in tail)/batch/1e6 for v in VERSIONS}
        ratios=[row['30'][0]/row['31'][0] for row in tail]
        result.append(dict(name=name,size=entry['size'],batch=batch,
                           p30_ms=ms['30'],p31_ms=ms['31'],speedup=ms['30']/ms['31'],
                           paired_median=st.median(ratios),wins=sum(x>1 for x in ratios)))
    assert len(result)==14
    return dict(faster=sum(x['speedup']>1 for x in result),
                geometric_mean=st.geometric_mean(x['speedup'] for x in result),
                paired_geometric_mean=st.geometric_mean(x['paired_median'] for x in result),
                workloads=result)

def main():
    start=utc()
    frozen={v:manifest(v) for v in VERSIONS}
    rows=workload_spec()
    meta=dict(begin_utc=start,cpu=CPU,controller=sorted(os.sched_getaffinity(0)),warmup_per_version=WARM,
              pairs_per_task=PAIRS,python=platform.python_version(),kernel=platform.release(),
              cpu_model=next(l.split(':',1)[1].strip() for l in Path('/proc/cpuinfo').read_text().splitlines() if l.startswith('model name')),
              gcc=sp.check_output(['gcc','-dumpfullversion'],text=True).strip(),
              versions=frozen,spec_source_sha256=digest(SUITE/'measure.py'))
    with tempfile.TemporaryDirectory() as td:
        work=Path(td)
        meta['rap_sha256']=rap(work)
        programs={name:build(work,name) for name,*_ in rows}
        data=[]
        for number,spec in enumerate(rows):
            print('Measuring',spec[0],flush=True)
            row=compare(work,*spec,number)
            row.update(programs[spec[0]])
            data.append(row)
    assert frozen=={v:manifest(v) for v in VERSIONS}
    payload=dict(meta,end_utc=utc(),workloads=data)
    summary=summarize(payload)
    for filename,content in [('raw.json',payload),('results.json',summary)]:
        (HERE/filename).write_text(json.dumps(content,indent=2)+'\n')
    print('Faster',summary['faster'],'gmean',summary['geometric_mean'])

if __name__=='__main__':
    main()
