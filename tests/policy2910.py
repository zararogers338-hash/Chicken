"""Check controller modes and trace consistency on generated executable code."""
import os, re, subprocess as sp, tempfile
from pathlib import Path

root=Path(__file__).resolve().parents[1]
kun=root/'bin/kun'
with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp)
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
    env.update(KUN_CACHE_DIR=str(d/'cache'),KUN_NATIVE_BACKEND='register')
    def run(*cmd,data=b'',**flags):
        p=sp.run(cmd,cwd=d,env=dict(env,**flags),input=data,capture_output=True,timeout=60)
        assert not p.returncode,(cmd,p.returncode,p.stderr[-800:])
        return p.stdout,p.stderr
    def native(src,mode,policy='on',data=b'',trace='1'):
        app=d/'probe'
        _,log=run(kun,'build','--force','--b29','--opt-stats',src,app,KUN_KFC3=mode,
                  KUN_KFC_ADAPT=policy,KUN_KFC3_TRACE=trace)
        stats={k.decode():int(n) for k,n in re.findall(rb'(\w+)=(\d+)',log)}
        out,err=run(app,data=data)
        return out,err,stats
    run('cc','-Wall','-Wextra','-Werror','-O2','-std=c11',root/'tests/policy2910.c','-o',d/'unit')
    print(run(d/'unit')[0].decode(),end='')
    counters=root/'examples/gc-observe299.kun'
    normal=native(counters,'0')
    auto=native(counters,'auto')
    forced=native(counters,'1')
    assert normal[0]==auto[0]==b'11\n5\n8\n1\n12\n' and not auto[1]
    assert not auto[2]['kfc3_sites'] and not auto[2]['feedback']
    assert forced[2]['kfc3_sites'] and not forced[2]['feedback']
    assert forced[0]==normal[0] and forced[2]['public_stats']==1
    assert b'public=1 native_mark=1' in forced[1] and b'minor' not in forced[1]
    indirect=d/'observe.kun'
    indirect.write_text('fn observe() -> int { return blocks() }\n'+
                        counters.read_text().replace('println(blocks())','println(observe())'))
    assert native(indirect,'auto')[:2]==normal[:2]
    print('PASS: automatic policy preserves direct and indirect heap observations, explicit generations remain available.')
    for src,data in [(root/'benchmarks/preview8/retained.kun',bytes([0,36,153,255])),
                     (root/'benchmarks/preview9/phases.kun',bytes([23,45,255])),
                     (root/'examples/fragmentation.kun',b'')]:
        oracle=native(src,'0',data=data)[0]
        for mode,policy in [('auto','on'),('1','legacy'),('1','off'),('1','on')]:
            out,err,s=native(src,mode,policy,data)
            assert s['kfc3_sites'] and s['adaptive']==(policy!='off')
            assert s['feedback']==(policy=='on') and out==oracle and err
            total=maximum=0
            for line in err.splitlines():
                a={k.decode():int(v) for k,v in re.findall(rb'(\w+)=(\d+)',line)}
                assert a['feedback']==s['feedback'] and 8192<=a['target']<=131072
                assert a['minor_limit'] in (7,15) and 0<=a['rate_mib_s']<=65535
                assert a['survivors']==a['old']+a['promoted']
                total+=a['pause_ns']
                maximum=max(maximum,a['pause_ns'])
                assert a['total_ns']==total and a['max_ns']==maximum
            assert total>0
        assert native(src,'auto',data=data,trace='0')[:2]==(oracle,b'')
    print('PASS: auto, fixed, legacy and measured policies, trace arithmetic, silent execution and output parity.')
