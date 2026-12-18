"""Preview 9 allocation pressure, adaptive target, and observable heap counts."""
from pathlib import Path
import os, re, subprocess as sp, tempfile, sys

root=Path(__file__).resolve().parents[1]
kun=root/'bin/kun'
fragment=root/'examples/fragmentation.kun'
example=root/'examples/gc-observe299.kun'
adaptive="""fn main() {
    gcstep(8)
    let i = 0
    while i < 140 {
        let a = array(int,2)
        a[0] = i
        i = i+1
    }
    gcstep(600)
    while i < 2200 {
        let b = array(int,140)
        b[0] = i
        i = i+1
    }
    println(i)
}"""
with tempfile.TemporaryDirectory() as td:
    d=Path(td)
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
    env.update(KUN_NATIVE_BACKEND='register',KUN_CACHE_DIR=str(d/'cache'))
    def run(*cmd,ok=True,data=b'',**flags):
        p=sp.run(cmd,cwd=d,capture_output=True,input=data,timeout=45,env=dict(env,**flags))
        assert (p.returncode==0)==ok,(cmd,p.returncode,p.stdout[:120],p.stderr[-650:])
        return p.stdout,p.stderr
    app=d/'test'
    def build(path,*extra,**opts):
        _,stats=run(kun,'build','--force','--b29','--opt-stats',*extra,path,app,**opts)
        return {k.decode():int(v) for k,v in re.findall(rb'(\w+)=(\d+)',stats)}
    run('cc','-O2','-Wall','-Wextra','-Werror','-std=c11',root/'tests/slide299.c',
        root/'seed/kfc_heap.c','-o',d/'slide')
    print(run(d/'slide')[0].decode(),end='')
    for mode in ('0','1'):
        opts=dict(KUN_KFC3=mode,KUN_KFC3_TRACE="1")
        for switches in [(),('--checked',)]:
            stats=build(fragment,*switches,**opts)
            assert stats['compaction_sites']>0
            out,trace=run(app)
            assert out=='2821\nold→young\n'.encode(),out
            if mode=='1':
                assert re.search(rb' major .* moved=[1-9]\d*',trace),trace
            else: assert not trace
        assert not build(fragment,KUN_KFC_COMPACT="off",**opts)['compaction_sites']
        assert b'E0305' in run(app,ok=False,KUN_KFC_HEAP='fixed')[1]
        build(example,KUN_KFC3=mode)
        assert run(app)[0]==b'11\n5\n8\n1\n12\n'
    print("PASS: fragmented old heap, checked mode, disabled relocation, post-major equality and pre-major counters.")
    src=d/'adaptive.kun'
    src.write_text(adaptive)
    for mode in ('on','off'):
        stats=build(src,KUN_KFC3="1",KUN_KFC3_TRACE="1",KUN_KFC_ADAPT=mode)
        assert stats['adaptive']==(mode=='on')
        out,trace=run(app)
        assert out==b'2200\n'
        targets=list(map(int,re.findall(rb'target=(\d+)',trace)))
        assert targets and all(8192<=v<=131072 for v in targets)
        if mode=='off': assert set(targets)=={65536}
        else: assert targets[0]==65536 and targets.index(8192)<targets.index(131072)
    print('PASS: nursery target shrinks to 8192 cells, grows to 131072, fixed mode stays at 65536.')
    chh,_=run(root/'bin/kun-front',data=src.read_bytes())
    feed,_=run(root/'bin/kun-high',data=chh)
    (d/'unit.chh').write_bytes(chh)
    (d/'unit.feed').write_bytes(feed+(root/'view/aviary.feed').read_bytes())
    image=(root/'seed/egg-app').read_bytes()
    marker=b'KFC299_PRESSURE_V1'
    assert image.count(marker)==1
    (d/'older').write_bytes(image.replace(marker,b'?'*len(marker)))
    native,log=run(sys.executable,'-I','-B',root/'tools/kun_native.py','--b29','--from-feed',
                   d/'older',d/'unit.feed','--kun',d/'unit.chh','--stats',KUN_KFC3='1')
    assert b'compaction_sites=0' in log and b'adaptive=0' in log
    app.write_bytes(native)
    app.chmod(0o755)
    assert run(app)==(b'2200\n',b'')
    print('PASS: templates without the P9 capability retain P8 operations.')
