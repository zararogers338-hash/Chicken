"""Policy use and fallback across compiled single units and old templates."""
from pathlib import Path
import os, re, sys, subprocess as sp, tempfile
root=Path(__file__).resolve().parents[1]
kun=root/'bin/kun'
with tempfile.TemporaryDirectory() as td:
    d=Path(td)
    env={k:v for k,v in os.environ.items() if not k.startswith(('CHICKEN_','KUN_','EGG_'))}
    env.update(KUN_NATIVE_BACKEND='register',KUN_CACHE_DIR=str(d/'cache'))
    def run(*cmd,data=b'',**flags):
        p=sp.run(cmd,cwd=d,input=data,capture_output=True,env=dict(env,**flags),timeout=60)
        assert not p.returncode,(cmd,p.returncode,p.stderr[-620:])
        return p.stdout,p.stderr
    run('cc','-O2','-Wall','-Wextra','-Werror','-std=c11',root/'tests/policy2912.c','-o',d/'probe')
    print(run(d/'probe')[0].decode(),end='')
    src=d/'churn.kun'
    src.write_text("""fn main() {
    let n = int(read())
    gcstep(n)
    let i = 0
    let total = 0
    while i < 30500 {
        let a = array(int,2+i%9)
        if a[1] != 0 { exit(12) }
        a[1]=i
        total=total+a[1]
        i=i+1
    }
    println(total)
}""")
    run(kun,'bytecode',src,d/'churn.cvm')
    expected=(str(sum(range(30500)))+'\n').encode()
    for step in (0,37):
        buf=bytes([step])
        assert run(root/'seed/egg-system',d/'churn.cvm',data=buf)==(expected,b'')
        for mode in ('0','1','auto'):
            for legacy in ('on','legacy'):
                app=d/'test'
                flags=dict(KUN_KFC3=mode,KUN_KFC3_TRACE='1',KUN_KFC_POLICY=legacy)
                _,info=run(kun,'build','--b29','--force','--opt-stats',src,app,**flags)
                enabled=mode!='0' and legacy=='on'
                assert int(re.search(rb'\bpolicy_v12=(\d+)',info)[1])==enabled
                result,trace=run(app,data=buf)
                assert result==expected
                if mode=='0':
                    assert not trace
                    continue
                rows=[dict(re.findall(rb'(\w+)=(\d+)',line)) for line in trace.splitlines()]
                assert rows and all(int(r[b'policy_v12'])==enabled for r in rows)
                budgets={int(r[b'budget']) for r in rows}
                if step or not enabled:
                    assert budgets=={step or 512}
                    assert len(rows)==30499//(step or 512)
                else:
                    assert budgets<={512,1024,2048} and 2048 in budgets and len(rows)<45
    default=d/'default'
    auto=d/'auto'
    _,stats=run(kun,'build','--b29','--opt-stats',src,default)
    run(kun,'build','--b29',src,auto,KUN_KFC3='auto')
    assert b'policy_v12=1' in stats and default.read_bytes()==auto.read_bytes()
    _,stats=run(kun,'build','--b29','--opt-stats',root/'examples/gc-observe299.kun',d/'obs')
    assert b'kfc3_sites=0 ' in stats and b'public_stats=1' in stats
    assert run(d/'obs')[0]==b'11\n5\n8\n1\n12\n'
    print('PASS: no flag equals auto for typed churn, while statistical observers retain KFC 2.0.')
    chh,_=run(root/'bin/kun-front',data=src.read_bytes())
    feed,_=run(root/'bin/kun-high',data=chh)
    (d/'unit.chh').write_bytes(chh)
    (d/'unit.feed').write_bytes(feed+(root/'view/aviary.feed').read_bytes())
    runtime=(root/'seed/egg-app').read_bytes()
    marker=b'KFC2912_ALLOCATION_V1'
    assert runtime.count(marker)==1
    (d/'old').write_bytes(runtime.replace(marker,b'?'*len(marker)))
    image,log=run(sys.executable,'-I','-B',root/'tools/kun_native.py','--b29','--from-feed',
        d/'old',d/'unit.feed','--kun',d/'unit.chh','--stats',KUN_KFC3='1')
    assert b'policy_v12=0' in log and b'feedback=1' in log
    app=d/'old-app';app.write_bytes(image);app.chmod(0o755)
    assert run(app,data=b'\x00')==(expected,b'')
    print('PASS: KFC 2/3/auto, legacy switch, default object budget, gcstep(37), output and old-capability fallback.')
