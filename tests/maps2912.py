"""Differential native dictionary execution with an independent Python oracle."""
from collections import Counter
import os,re,sys,subprocess as sp,tempfile
from pathlib import Path

root=Path(__file__).resolve().parents[1]
program=r'''
import std.string
fn count(data: strs, keys: strs) {
    let m=Map<string,int>()
    let i=0
    while i<len(data) {
        let k=data[i]
        m.put(k,m.get(k,17)+3)
        i=i+1
    }
    i=0
    println(m.len())
    while i<len(keys) {
        println(m.get(keys[i],-1))
        i=i+1
    }
}
fn main() {
    let keys=array(string,367)
    let events=array(string,5003)
    let i=0
    while i<len(keys) {
        keys[i]=string.concat("鸡\0",string.from_int(i%317))
        i=i+1
    }
    kfc()
    i=0
    while i<len(events) {
        events[i]=keys[(13*i+7)%367]
        i=i+1
    }
    count(events,keys)
}
'''
freq=Counter(((13*i+7)%367)%317 for i in range(5003))
expected=(''.join(str(v)+'\n' for v in [len(freq),*[17+3*freq[i%317] for i in range(367)]])).encode()
with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp)
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
    env.update(KUN_CACHE_DIR=str(d/'cache'),KUN_NATIVE_BACKEND='register')
    def run(*cmd,data=b'',**opts):
        p=sp.run(cmd,cwd=d,input=data,env=dict(env,**opts),capture_output=True,timeout=60)
        assert not p.returncode,(cmd,p.returncode,p.stderr[-800:])
        return p.stdout,p.stderr
    run('cc','-std=c11','-Wall','-Wextra','-Werror','-O2',root/'tests/maps2912.c',
        root/'seed/kfc_heap.c','-o',d/'unit')
    print(run(d/'unit')[0].decode(),end='')
    src=d/'probe.kun'
    src.write_text(program)
    kun=root/'bin/kun'
    run(kun,'bytecode',src,d/'ref.cvm')
    assert run(root/'seed/egg-system',d/'ref.cvm')==(expected,b'')
    for gc in ['0','1']:
        for adapt in ['on','off']:
            app=d/(gc+adapt)
            _,log=run(kun,'build','--b29','--opt-stats',src,app,KUN_KFC3=gc,KUN_MAP_ADAPT=adapt)
            stats=dict(re.findall(rb'(\w+)=(\d+)',log))
            assert stats[b'map_index_sites']==b'1' and int(stats[b'map_adapt_sites'])==(adapt=='on'),log
            assert run(app)==(expected,b'')
    chh,_=run(root/'bin/kun-front',data=src.read_bytes())
    feed,_=run(root/'bin/kun-high',data=chh)
    (d/'test.chh').write_bytes(chh)
    (d/'test.feed').write_bytes(feed+(root/'view/aviary.feed').read_bytes())
    marker=b'KUN2912_MAP_ADAPT_V1'
    stub=(root/'seed/egg-app').read_bytes()
    assert stub.count(marker)==1
    (d/'prior').write_bytes(stub.replace(marker,b'?'*len(marker)))
    code,log=run(sys.executable,'-I','-B',root/'tools/kun_native.py','--b29','--from-feed',
                 d/'prior',d/'test.feed','--kun',d/'test.chh','--stats')
    assert b'map_index_sites=1 ' in log and b'map_adapt_sites=0' in log
    app=d/'compat'
    app.write_bytes(code);app.chmod(0o755)
    assert run(app)==(expected,b'')
    print('PASS: all 367 values agree across VM, Python, two KFC modes, P11 fallback and both map settings.')

