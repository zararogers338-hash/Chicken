"""Capture the actual build environment and require a fresh sample for every cell."""
from pathlib import Path
import hashlib, os, platform, subprocess as sp, sys, json
from datetime import datetime, timezone
from measure import cpu, root, spec, work, ref
p=Path(os.environ['P'])
raw=root/'raw'
stamp=Path(os.environ['TMPDIR'])/'awfy-start'
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def read(*args):
    return sp.check_output(args,text=True).strip()
def check_fresh(path):
    if path.stat().st_mtime_ns < stamp.stat().st_mtime_ns:
        raise ValueError(f'old data: {path}')
def utc(t):
    return datetime.fromtimestamp(t,tz=timezone.utc).isoformat()
executables={}
for name,_,_,_ in spec:
    for engine in ('kun','v8','c'):
        check_fresh(raw/f'{name}.{engine}.json')
    log=raw/f'{name}.build.log'
    check_fresh(log)
    check_fresh(work/name)
    if '0.31.0' not in log.read_text():
        raise RuntimeError(f'unexpected compiler: {log}')
    if not all(k in log.read_text() for k in ('Graph.live native','Flow.decode native')):
        raise RuntimeError(f'missing native IR evidence in {log}')
    executables[name]=sha(work/name)
for name in ('cbench','cmore'):
    check_fresh(work/name)
    executables[name]=sha(work/name)
for name in ('NBody.energy.json','cross-check.json','gcc.txt','node.txt'):
    check_fresh(raw/name)
for manifest,folder in [('js.sha256',ref),('input.sha256',work)]:
    for line in (raw/manifest).read_text().splitlines():
        digest,name=line.split()
        assert sha(folder/name)==digest
info=dict(
    guest_cpu=next(l.split(':',1)[1].strip() for l in Path('/proc/cpuinfo').read_text().splitlines() if l.startswith('model name')),
    kernel=platform.release(),machine=platform.machine(),python=sys.version.split()[0],
    timing_cpu=int(cpu),controller_cpu=sorted(os.sched_getaffinity(0)),
    compiler='Kun 0.31.0 B-29 register',
    node=read('node','-p','process.versions.node'),v8=read('node','-p','process.versions.v8'),
    gcc=read('gcc','-dumpfullversion'),sampling='4 warmup batches, 7 measured, median per invocation',
    begin_utc=utc(stamp.stat().st_mtime),end_utc=datetime.now(timezone.utc).isoformat(),
    compiler_files={k:sha(p/k) for k in ('bin/kun','bin/kun-front','bin/kun-high','seed/egg-app',
        'tools/kun_native.py','tools/b29_nest_codegen.py','tools/b29_nest_ir.py','tools/b29_nest_backend.py','tools/b29_nest_decode.py',
        'tools/b29_nest_leaf.py','tools/kun_opt.py','tools/b29_plan.py','tools/b29_stream.py','tools/b29_schedule.py','seed/bytes2914.inc','tools/b29_chain.py','bin/kun-ssa','src/kun-ssa.kun','tools/b29_types.py','tools/b29_ssa.py','bin/kun-ir','tools/kun_ir.py','src/kun-ir.kun','bin/kun-feed-opt','bin/kun-egraph','bin/kun-chn3','seed/numeric2913.c','seed/tier2917.c')},
    measured_binaries=executables)
manifest=p/'benchmarks/0.31.0/compiler.sha256'
if manifest.is_file():
    sp.run(['sha256sum','--check','--quiet',str(manifest)],cwd=p,check=True)
    info.update(compiler_manifest_sha256=sha(manifest),compiler_manifest_files=len(manifest.read_text().splitlines()))
(raw/'environment.json').write_text(json.dumps(info,indent=2)+'\n')
