"""Verify the scoped content index, shutdown switch, ABI capability and both collectors."""
from pathlib import Path
from collections import Counter
import os, re, subprocess as sp, sys, tempfile

root=Path(__file__).resolve().parents[1]
program=r'''
import std.string
fn histogram(data: strs, names: strs) {
    let counts=Map<string,int>()
    let i=0
    while i<len(data) {
        let k=data[i]
        counts.put(k,counts.get(k,0)+3)
        i=i+1
    }
    let sum=counts.len()
    i=0
    while i<len(names) {
        sum=sum+(i+1)*counts.get(names[i],0)
        i=i+1
    }
    println(sum)
}
fn main() {
    let names=array(string,397)
    let data=array(string,5003)
    let i=0
    while i<len(names) {
        names[i]=string.concat("区\0",string.from_int(i%281))
        i=i+1
    }
    kfc()
    i=0
    while i<len(data) {
        data[i]=names[(43*i+11)%397]
        i=i+1
    }
    histogram(data,names)
}
'''
keys=[i%281 for i in range(397)]
counts=Counter(keys[(43*i+11)%397] for i in range(5003))
expected=f'{len(counts)+sum(3*(i+1)*counts[k] for i,k in enumerate(keys))}\n'.encode()
with tempfile.TemporaryDirectory() as td:
    d=Path(td)
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
    env.update(KUN_NATIVE_BACKEND='register',KUN_CACHE_DIR=str(d/'cache'))
    def run(*cmd,data=b'',**flags):
        p=sp.run(cmd,input=data,cwd=d,env=dict(env,**flags),capture_output=True,timeout=45)
        assert p.returncode==0,(cmd,p.returncode,p.stderr[-600:])
        return p.stdout,p.stderr
    run('cc','-std=c11','-O2','-Wall','-Wextra','-Werror',root/'tests/map2910.c',
        root/'seed/kfc_heap.c','-o',d/'heap')
    print(run(d/'heap')[0].decode(),end='')
    src=d/'count.kun'
    src.write_text(program,encoding='utf8')
    kun=root/'bin/kun'
    run(kun,'bytecode',src,d/'unit.cvm')
    assert run(root/'seed/egg-system',d/'unit.cvm')==(expected,b'')
    for gen in ('0','1'):
        for backend in ('index','legacy'):
            app=d/(backend+gen)
            _,log=run(kun,'build','--b29','--opt-stats',src,app,KUN_MAP_BACKEND=backend,KUN_KFC3=gen)
            stats=dict(re.findall(rb'(\w+)=(\d+)',log))
            assert stats[b'dynamic_maps']==b'1' and int(stats[b'map_index_sites'])==(backend=='index'),log
            assert run(app)==(expected,b'')
    chh,_=run(root/'bin/kun-front',data=src.read_bytes())
    feed,_=run(root/'bin/kun-high',data=chh)
    (d/'unit.chh').write_bytes(chh)
    (d/'unit.feed').write_bytes(feed+(root/'view/aviary.feed').read_bytes())
    image=(root/'seed/egg-app').read_bytes()
    marker=b'KUN2910_MAP_INDEX_V1'
    assert image.count(marker)==1
    (d/'prior').write_bytes(image.replace(marker,b'?'*len(marker)))
    code,log=run(sys.executable,'-I','-B',root/'tools/kun_native.py','--b29','--from-feed',
                 d/'prior',d/'unit.feed','--kun',d/'unit.chh','--stats')
    assert b'map_index_sites=0' in log and b'dynamic_maps=1 ' in log
    app=d/'compat'
    app.write_bytes(code)
    app.chmod(0o755)
    assert run(app)==(expected,b'')
    print('PASS: content-keyed index, legacy mode, unmarked template, NUL and duplicate keys agree with VM in both collectors.')
