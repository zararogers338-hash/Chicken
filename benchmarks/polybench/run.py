#!/usr/bin/env python3
"""PolyBench/C 4.2.1 beta. Four-way 0.30.0 / 0.31.0 replay of the locked preview13 sources and oracle manifest."""
import argparse
import collections
import itertools
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import shutil
import signal
import statistics
import struct
import subprocess as sp
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
# The input reference.py is code. Verify the archive/manifest and driver
# before importing it. All filesystem locations are supplied by the caller.
ORIGINAL = {
    "reference.py":"0a2a936ab0777a6857ddb4d36a557c3c945aa5ac0b095512d8d0879838f9562b",
    "inputs.json":"de00386f43239dbfb796a8f2bd441df86fde6394f89a743bff4269ee9dc0f455",
    "upstream.sha256":"9734d6ad630c6d1fa3430b744403504c3f582deaf133e8043ad4daec07baf49c"
}
pre=argparse.ArgumentParser(add_help=False)
pre.add_argument('--suite',type=Path,default=HERE.parent/'preview13')
pre.add_argument('--new',type=Path,default=HERE.parents[1])
early,_=pre.parse_known_args()
BASE=early.suite.resolve()
if not (BASE/'inputs.json').is_file():
    BASE=early.new.resolve()/'benchmarks'/'preview13'
if not (BASE/'inputs.json').is_file():
    raise SystemExit('Supply --suite /path/to/preview13 or --new /path/to/full-0.31.0')
for file,expected_hash in ORIGINAL.items():
    if hashlib.sha256((BASE/file).read_bytes()).hexdigest()!=expected_hash:
        raise SystemExit('Input verification failed: '+file)
sys.path.insert(0,str(BASE))
import reference as ref

TAGS = ('b30', 'b31', 'v8', 'gcc')
MEDIUM = ('atax', 'bicg', 'gemm', 'jacobi-2d')
LOCK = json.loads((BASE/'inputs.json').read_text())
# Three distinct balanced four-row orders. In each block every program
# appears once per position and precedes every other program twice.
DESIGNS = ((0, 1, 2, 3), (0, 1, 3, 2), (0, 2, 1, 3))
def schedule(index, round_no):
    design = DESIGNS[(index + round_no//4) % len(DESIGNS)]
    shift = (round_no + index) % 4
    return tuple(TAGS[design[(x+shift)%4]] for x in (0, 1, 3, 2))

def check_order(order, n):
    if len(order)!=n or any(sorted(row)!=sorted(TAGS) for row in order):
        raise ValueError('bad trial sequence')
    for col in zip(*order):
        if collections.Counter(col)!={x:n//4 for x in TAGS}:
            raise ValueError('unbalanced position')
    for a,b in itertools.combinations(TAGS,2):
        if sum(row.index(a)<row.index(b) for row in order)!=n//2:
            raise ValueError('unbalanced pair')

def sha(p): return ref.digest(Path(p).read_bytes())
def verify_inputs():
    ref.verify()
    if set(LOCK['small'])!=set(ref.FILES) or tuple(LOCK['medium'])!=MEDIUM:
        raise ValueError('unexpected PolyBench manifest')
    for rel,h in LOCK['sources'].items():
        if sha(BASE/rel)!=h:
            raise ValueError('input has changed: '+rel)

def run(cmd, directory, env):
    p = sp.run(cmd,cwd=directory,env=env,capture_output=True,timeout=120)
    if p.returncode:
        raise RuntimeError((cmd,p.returncode,p.stdout[-500:],p.stderr[-3000:]))
    return p

def build_medium(name,d,env):
    path=BASE/'medium'
    src=path/'driver.c'
    c=d/(name+'-gcc')
    oracle=d/(name+'-oracle')
    flags=['-ffp-contract=off','-DMEDIUM_DATASET','-DCASE='+str(1+MEDIUM.index(name)),
           '-I'+str(path/'official'),'-ffunction-sections','-Wl,--gc-sections',src]
    run(['gcc','-O0','-DORACLE',*flags,'-o',oracle],d,env)
    raw=run([oracle],d,env).stdout
    sizes=LOCK['medium'][name]['size']
    if len(raw)!=8*sum(sizes): raise ValueError(name+' reference length')
    vals=struct.unpack('<%dd'%sum(sizes),raw)
    if not all(math.isfinite(x) for x in vals) or min(vals)==max(vals):
        raise ValueError(name+' non-finite or degenerate reference')
    hashes=[]
    off=0
    for n in sizes:
        a,b=1469598103934665603,7809847782465536322
        for (v,) in struct.iter_unpack('<Q',raw[off:off+n*8]):
            a=(a*1099511628211+v)%(1<<64)
            b=(b*11400714819323198485+v)%(1<<64)
        off+=n*8
        hashes.extend([str(a),str(b)])
    run(['gcc','-O3','-march=native',*flags,'-o',c],d,env)
    return c, dict(size=sizes,expected=hashes,minimum=min(vals),maximum=max(vals),
                   oracle_sha256=ref.digest(raw),generated_c_sha256=sha(src))

def abort(*unused): raise TimeoutError('kernel did not return within 30 seconds')

def request(worker,expected):
    signal.alarm(30)
    try:
        worker.stdin.write(b'\x01')
        if worker.stdout.readline()!=b'1\n': raise ValueError('prepare handshake')
        start=time.perf_counter_ns()
        worker.stdin.write(b'\x02')
        if worker.stdout.readline()!=b'2\n': raise ValueError('compute handshake')
        elapsed=time.perf_counter_ns()-start
        worker.stdin.write(b'\x03')
        got=[worker.stdout.readline().strip().decode('ascii') for _ in expected]
        if got!=expected: raise ValueError(('wrong output digests',got,expected))
        return elapsed
    finally:
        signal.alarm(0)

def compete(name,index,commands,d,env,expected,batch,rounds,warmups):
    raw={k:[] for k in TAGS}
    warm={k:[] for k in TAGS}
    order=[]
    warm_order=[]
    workers={}
    try:
        for k in TAGS:
            workers[k]=sp.Popen(commands[k],cwd=d,env=env,stdin=sp.PIPE,stdout=sp.PIPE,bufsize=0)
        for i in range(-warmups,rounds):
            row=schedule(index,i)
            (order if i>=0 else warm_order).append(row)
            for k in row:
                try: ns=request(workers[k],expected)
                except Exception as e: raise RuntimeError(('trial failed',name,k,i)) from e
                (raw if i>=0 else warm)[k].append(ns)
        for worker in workers.values():
            worker.stdin.write(b'\xff')
            worker.stdin.close()
            if worker.wait(timeout=6)!=0 or worker.stdout.read():
                raise RuntimeError('bad worker exit or extra output in '+name)
    finally:
        for worker in workers.values():
            if worker.poll() is None:
                worker.kill()
                worker.wait()
            if not worker.stdin.closed: worker.stdin.close()
            worker.stdout.close()

    check_order(order,rounds)
    if not all(len(raw[k])==rounds and min(raw[k])>0 and len(warm[k])==warmups for k in TAGS):
        raise ValueError('missing or invalid samples for '+name)
    ms={k:[v/(1e6*batch) for v in raw[k]] for k in TAGS}
    med={k:statistics.median(ms[k]) for k in TAGS}
    p95={k:sorted(ms[k])[math.ceil(.95*rounds)-1] for k in TAGS}
    wins={k:sum(x<y for x,y in zip(ms['b31'],ms[k])) for k in TAGS if k!='b31'}
    return dict(verified=True,batch=batch,order=order,warmup_order=warm_order,raw_batch_ns=raw,
                warmup_batch_ns=warm,workload_ms=ms,medians_ms=med,p95_ms=p95,b31_faster_rounds=wins)

def kun_image(tag,src,d,env,compilers,controls):
    exe=d/(src.stem+'-'+tag)
    # The old compiler sees exactly the source consumed by the new compiler.
    log=run([compilers[tag],'build','--b29','--opt-stats',src,exe],d,
            dict(env,**controls) if tag=='b31' else env).stderr.decode()
    if exe.read_bytes()[-4:]!=b'CHN3' or 'B-29 CHN3:' not in log:
        raise ValueError('B-29 native target was not generated for '+src.name)
    return exe,log.replace(str(d),'$BUILD').replace(str(BASE),'$SUITE').replace(str(compilers[tag].parent.parent),'$TOOLCHAIN')

def measure(name,d,env,args,compilers):
    dataset=args.dataset
    locked=LOCK[dataset][name]
    folder=BASE/('small/ports' if dataset=='small' else 'medium')
    kun=folder/(name+'.kun')
    js=folder/(name+'.cjs')
    if dataset=='small':
        expected=ref.reference(name,d)
        c=ref.build(name,d)
        expected['generated_c_sha256']=sha(d/(name+'-worker.c'))
    else:
        c,expected=build_medium(name,d,env)
    expected.update(kun_sha256=sha(kun),js_sha256=sha(js))
    for field in ('oracle_sha256','expected','size','kun_sha256','js_sha256','generated_c_sha256'):
        if field in locked and locked[field]!=expected[field]:
            raise ValueError(f'{name} modified reference or source: {field}')
    cmds=dict(v8=[args.node,js],gcc=[c])
    logs={}
    for tag in compilers:
        exe,logs[tag]=kun_image(tag,kun,d,env,compilers,args.controls)
        cmds[tag]=[exe]
    item=compete(name,list(LOCK[dataset]).index(name),cmds,d,env,expected['expected'],
                 locked['batch'],args.rounds,args.warmups)
    spec=ref.DETAILS[name]
    item.update(expected,shape=spec[dataset.upper()],params=spec['params'],group=spec['category'],
                datatype='int' if spec['datatype']=='int' else 'double',compile_log=logs,
                native_sha256={k:sha(cmds[k][0]) for k in ('b30','b31','gcc')})
    return item

def empty(d,env,compilers,args):
    src=d/'empty.kun'
    src.write_text("""fn main() {
        while read() < 255u {
            println(1)
            if read() != 2u { exit(62) }
            println(2)
            if read() != 3u { exit(63) }
            println(0)
        }
    }""")
    js=d/'empty.cjs'
    js.write_text("""const fs=require('node:fs'), b=Buffer.alloc(1);
    function get(){return fs.readSync(0,b,0,1,null)===1?b[0]:255}
    function send(x){fs.writeSync(1,String(x)+'\\n')}
    while(get()===1){send(1);if(get()!==2)process.exit(62);send(2);if(get()!==3)process.exit(63);send(0)}""")
    (d/'empty.c').write_text("""#include <stdio.h>
    int main(void){setvbuf(stdout,NULL,_IONBF,0);while(getchar()==1){
    puts("1");if(getchar()!=2)return 62;puts("2");if(getchar()!=3)return 63;puts("0");}return 0;}""")
    run(['gcc','-O3',d/'empty.c','-o',d/'empty-gcc'],d,env)
    cmds=dict(gcc=[d/'empty-gcc'],v8=[args.node,js])
    for tag in compilers:
        cmds[tag]=[kun_image(tag,src,d,env,compilers,args.controls)[0]]
    return compete('empty',0,cmds,d,env,['0'],1,120,30)

def arguments():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--suite',type=Path,help='original preview13 input directory')
    p.add_argument('dataset',choices=['small','medium'])
    p.add_argument('--old',type=Path,required=True,help='0.30.0 root')
    p.add_argument('--new',type=Path,default=HERE.parents[1],help='0.31.0 root')
    p.add_argument('--node',default='node')
    p.add_argument('--cpu',type=int,default=min(os.sched_getaffinity(0)))
    p.add_argument('--rounds',type=int,default=12)
    p.add_argument('--warmups',type=int)
    p.add_argument('--cases',nargs='+')
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--b31-env',metavar='KUN_OPTION=value',action='append',default=[])
    a=p.parse_args()
    if a.warmups is None: a.warmups=12 if a.dataset=='small' else 6
    if not a.cases: a.cases=list(LOCK[a.dataset])
    if a.rounds<4 or a.rounds%4 or a.warmups<1:
        p.error('use a multiple of four rounds and positive warmups')
    if a.cpu not in os.sched_getaffinity(0) or not a.out.parent.is_dir() or a.out.exists():
        p.error('choose an allowed CPU and a fresh output path')
    if len(set(a.cases))!=len(a.cases) or not set(a.cases)<=set(LOCK[a.dataset]):
        p.error('use distinct case names from the selected dataset')
    node=shutil.which(a.node)
    if not node: p.error('a Linux Node.js executable is required')
    a.node=Path(node).resolve()
    a.controls={}
    for setting in a.b31_env:
        k,sep,v=setting.partition('=')
        if not sep or not re.fullmatch('KUN_[A-Z0-9_]+',k) or not v:
            p.error('invalid 0.31-only environment override')
        a.controls[k]=v
    return a

def main():
    if not __debug__:raise RuntimeError('do not disable assertions')
    args=arguments()
    verify_inputs()
    if platform.system()!='Linux' or platform.machine()!='x86_64':
        raise RuntimeError('Linux x86-64 required')
    signal.signal(signal.SIGALRM,abort)
    os.sched_setaffinity(0,{args.cpu})
    compilers={'b30':args.old.resolve()/'bin/kun','b31':args.new.resolve()/'bin/kun'}
    with tempfile.TemporaryDirectory(prefix='poly31-') as tmp:
        d=Path(tmp)
        env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_','PYTHON','NODE_','V8_','OMP_','GOMP_'))}
        env.update(LC_ALL='C.UTF-8',KUN_CACHE_DIR=str(d/'cache'),KUN_NATIVE_BACKEND='register',OMP_NUM_THREADS='1')
        versions={}
        for tag,kun in compilers.items():
            ver=run([kun,'--version'],d,env).stdout.decode().strip()
            if ver.split()[:2]!=['Kun','0.'+tag[1:]+'.0']:
                raise ValueError('unexpected compiler version for '+tag+': '+ver)
            versions[tag]=ver
        manifests={}
        for tag,kun in compilers.items():
            root=kun.parent.parent
            manifest=root/'benchmarks'/('0.'+tag[1:]+'.0')/'compiler.sha256'
            run(['sha256sum','--check','--quiet',manifest],root,env)
            manifests[tag]={'sha256':sha(manifest),'entries':len(manifest.read_text().splitlines())}
        query='JSON.stringify([process.platform,process.arch,process.version,process.versions.v8])'
        system,arch,versions['node'],versions['v8']=json.loads(run([args.node,'-p',query],d,env).stdout)
        if system!='linux' or arch!='x64':raise ValueError('expected Linux x64 Node.js')
        versions['gcc']=run(['gcc','--version'],d,env).stdout.decode().splitlines()[0]
        report=dict(suite='PolyBench/C 4.2.1 beta',dataset=args.dataset.upper(),rounds=args.rounds,
                    warmups=args.warmups,versions=versions,cpu=args.cpu,platform=platform.platform(),
                    cpu_model=next(l.split(':',1)[1].strip() for l in Path('/proc/cpuinfo').read_text().splitlines() if l.startswith('model name')),
                    sources={x:sha(BASE/x) for x in ['reference.py','inputs.json','upstream.sha256']},
                    compiler_manifests=manifests,driver_sha256=sha(HERE/'run.py'),
                    b31_compile_env=args.controls,empty=empty(d,env,compilers,args),cases={})
        for case in args.cases:
            entry=measure(case,d,env,args,compilers)
            report['cases'][case]=entry
            print(case,entry['medians_ms'],flush=True)
        for tag,kun in compilers.items():
            root=kun.parent.parent
            manifest=root/'benchmarks'/('0.'+tag[1:]+'.0')/'compiler.sha256'
            run(['sha256sum','--check','--quiet',manifest],root,env)
            if sha(manifest)!=manifests[tag]['sha256']:raise ValueError('compiler changed mid-run')
        report['complete']=set(report['cases'])==set(LOCK[args.dataset])
        report['medians_ms']={k:v['medians_ms'] for k,v in report['cases'].items()}
        report['verified']=True
        with args.out.open('x') as f:
            json.dump(report,f,indent=2,allow_nan=False,ensure_ascii=False)
if __name__=='__main__':
    main()
