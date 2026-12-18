"""KFC 3 is opt-in, on real CHN3 allocations. Check both cohorts and fallbacks."""
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'tools'))
import kfc_abi as K

kun=root/'bin/kun'
vm=root/'seed/egg-system'
source=root/'examples/kfc3.kun'

pressure="""
fn main() {
    let old = array(int,300000)
    old[0] = 71
    kfc()
    gcstep(1)
    let tag = array(int,1)
    tag[0] = 17
    old = array(int,200000)
    old[0] = 73
    old = resize(old,200000)
    let i = 0
    while i < 32 {
        old = resize(old,1 + i%13)
        i = i + 1
    }
    kfc()
    println(old[0])
    println(tag[0])
    println(blocks())
}
"""

def run(*cmd, data=b'', flags=None):
    p=sp.run(cmd,input=data,capture_output=True,cwd=d,timeout=30,
             env=dict(env,**(flags or {})))
    assert p.returncode==0,(cmd,p.returncode,p.stdout[:180],p.stderr[:800])
    return p.stdout,p.stderr

def compile_source(src,name,**flags):
    app=d/name
    _,log=run(kun,'build','--b29','--opt-stats',src,app,flags=flags)
    sites=re.search(rb'\bkfc3_sites=(\d+)',log)
    assert sites,log
    return app,int(sites[1])

with tempfile.TemporaryDirectory(prefix='kun-gen-') as td:
    d=Path(td)
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
    env.update(KUN_CACHE_DIR=str(d/'cache'),KUN_NATIVE_BACKEND='register')
    run('cc','-std=c11','-O2','-Wall','-Wextra','-Werror',root/'tests/kfc297.c',
        root/'seed/kfc_heap.c','-o',d/'check')
    print(run(d/'check')[0].decode().strip())
    run(kun,'bytecode',source,d/'baseline.cvm')
    oracle,err=run(vm,d/'baseline.cvm')
    assert oracle=="76\n177\na老鸡\n177\na老鸡\n4\n11\n9\n".encode() and not err
    plain,count=compile_source(source,"plain",KUN_KFC3_TRACE='1')
    assert count==0 and run(plain)==(oracle,b'')
    quiet,count=compile_source(source,"quiet",KUN_KFC3='1')
    assert count>0 and run(quiet)==(oracle,b'')
    fallback,count=compile_source(source,"fallback",KUN_KFC3='1',KUN_GC_BACKEND='reference')
    assert count==0 and run(fallback)==(oracle,b'')
    # Counter observers now deliberately use precise full sweeps. Keep the
    # original workload and independently test the original minor schedule
    # with only the three observer reads omitted.
    observed,count=compile_source(source,"observed",KUN_KFC3='1',KUN_KFC3_TRACE='1')
    value,events=run(observed)
    assert count and value==oracle and events.count(b'public=1')==11
    clean=d/'generation.kun'
    clean.write_text(source.read_text().split('    println(blocks())')[0]+'}\n')
    source=clean
    oracle=oracle.removesuffix(b'4\n11\n9\n')
    traced,count=compile_source(source,"traced",KUN_KFC3='1',KUN_KFC3_TRACE='1')
    out,trace=run(traced)
    assert count and out==oracle
    lines=trace.splitlines()
    assert len(lines)==11 and all(row.startswith(b'KFC3 ') for row in lines),trace
    assert [n+1 for n,line in enumerate(lines) if b' major ' in line]==[1,9,11],trace
    assert b'old=3 promoted=4 reclaimed=4 survivors=7 cross=2' in lines[1],trace
    assert b'reclaimed=16 survivors=5' in lines[8],trace
    for i,row in enumerate(lines,1):
        stats={k:int(v) for k,v in re.findall(rb'(\w+)=(\d+)',row)}
        assert stats[b'cycle']==i
        assert stats[b'old']+stats[b'promoted']==stats[b'survivors']
    print('PASS: KFC3 explicit selection and tracing, 8 minor and 3 major cycles, old parent preserves two young targets.')

    stress=d/'pressure.kun'
    stress.write_text(pressure)
    run(kun,'bytecode',stress,d/'stress.cvm')
    reference,err=run(vm,d/'stress.cvm')
    assert reference==b'73\n17\n2\n' and not err
    large,count=compile_source(stress,'pressure',KUN_KFC3='1',KUN_KFC3_TRACE='1')
    result,log=run(large)
    assert count and result==reference and b'public=1' in log
    stress.write_text(pressure.replace("    println(blocks())",""))
    fast,count=compile_source(stress,'young-pressure',KUN_KFC3='1',KUN_KFC3_TRACE='1')
    result,log=run(fast)
    assert count and result==reference.removesuffix(b'2\n') and b' minor ' in log and b' major ' in log
    print('PASS: KFC3 pressure fallback, resize source and contents survive a pressure-induced major collection.')

    # A template with no matching capability string must retain the old calls.
    chh,_=run(root/'bin/kun-front',data=source.read_bytes())
    feed,_=run(root/'bin/kun-high',data=chh)
    (d/'unit.chh').write_bytes(chh)
    (d/'unit.feed').write_bytes(feed+(root/'view/aviary.feed').read_bytes())
    image=(root/'seed/egg-app').read_bytes()
    assert image.count(K.GEN_MARKER)==1
    for current in (True,False):
        runtime=d/'template'
        runtime.write_bytes(image if current else image.replace(K.GEN_MARKER,b'?'*len(K.GEN_MARKER)))
        data,log=run(sys.executable,'-I','-B',root/'tools/kun_native.py','--b29','--from-feed',
                     runtime,d/'unit.feed','--kun',d/'unit.chh','--stats',
                     flags={'KUN_KFC3':'1','KUN_KFC3_TRACE':'1'})
        assert bool(int(re.search(rb'\bkfc3_sites=(\d+)',log)[1]))==current,log
        app=d/'image'
        app.write_bytes(data)
        app.chmod(0o755)
        value,events=run(app)
        assert value==oracle and (b'KFC3 minor' in events)==current
    print('PASS: unavailable KFC3 ABI marker uses the existing collector, including with explicit opt-in.')

