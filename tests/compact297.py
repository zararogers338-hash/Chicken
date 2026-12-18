"""Compact heap accounting, cross-call lifetimes, recursion and marker fallback."""
from pathlib import Path
import os,re,subprocess as sp,tempfile
root=Path(__file__).resolve().parents[1]
kun=root/'bin/kun'
vm=root/'seed/egg-system'
def run(*cmd,flags=None,data=b'',ok=True):
    p=sp.run(cmd,cwd=d,env=dict(env,**(flags or {})),input=data,capture_output=True,timeout=45)
    if ok and p.returncode:
        raise AssertionError((cmd,p.returncode,p.stderr[:600]))
    return p.returncode,p.stdout,p.stderr

def build(src,tag,**flags):
    app=d/tag
    _,_,log=run(kun,'build','--b29','--opt-stats',src,app,flags=flags)
    return app,{s:int(v) for s,v in re.findall(r'(\w+)=(\d+)',log.decode())}

with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp)
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
    env.update(KUN_NATIVE_BACKEND='register',KUN_CACHE_DIR=str(d/'cache'))
    for module in ('compact297','mask297'):
        exe=d/module
        run('cc','-std=c11','-O2','-Werror','-Wall','-Wextra',root/f'tests/{module}.c',
            root/'seed/json24.c',root/'seed/kfc_heap.c','-o',exe)
        _,out,_=run(exe)
        if module=='compact297':
            assert out==(root/'benchmarks/preview7/heap.txt').read_bytes(),out
            print('PASS: identical rooted input, compact heap block and payload savings, invalid cells and budget rollback.')
        else:
            print(out.decode().strip())
    for name,expected in (('records',5000),('documents',10500),('deep',307250)):
        src=root/'benchmarks'/(name+'.kun')
        fast,stats=build(src,name)
        assert stats['compact_parse']==1 and stats['compact_reads']>=2,stats
        if name!='deep':assert stats['compact_literals']>0
        assert run(fast)[1]==f"{expected}\n".encode()
    src=root/'benchmarks/records.kun'
    for k,flags in enumerate([dict(KUN_JSON_COMPACT='off'),dict(KUN_JSON_BACKEND='reference'),
                              dict(KUN_GC_BACKEND='reference'),dict(KUN_JSON_KEYS='off')]):
        app,stats=build(src,'off'+str(k),**flags)
        assert stats['compact_parse']==int(k==3) and not stats['compact_literals']
        assert run(app)[1]==b'5000\n'
    observed=d/'observer.kun'
    observed.write_text(src.read_text().replace('println(total)','println(total); println(blocks())'))
    _,stats=build(observed,'obs')
    assert stats['compact_parse']==0
    print('PASS: compact parser, literal and dynamic keys, observer and reference gates.')
    for short,values in [('stack',(10,11)),('deep',(6,7))]:
        src=root/f'tests/compact-{short}297.kun'
        cvm=d/(short+'.cvm')
        run(kun,'bytecode',src,cvm)
        exe,stats=build(src,'edge-'+short)
        assert not stats['compact_parse']
        for x in values:
            truth=run(vm,cvm,data=bytes([x]),ok=False)
            assert truth[0]==70 and b'E0311' in truth[2],truth
            assert run(exe,data=bytes([x]),ok=False)==truth
    print('PASS: recursive consumer and recursive producer preserve original frame-capacity diagnostics.')
    src=root/'tests/compact-live297.kun'
    run(kun,'bytecode',src,d/'live.cvm')
    _,output,err=run(vm,d/'live.cvm')
    assert output.startswith(b'524294\n-9223372036854775808\ninvalid integer\n') and not err
    for k,flags in enumerate([{},dict(KUN_KFC3='1',KUN_KFC3_TRACE='1'),dict(KUN_REFERENCE='1')]):
        exe,stats=build(src,'live'+str(k),**flags)
        assert stats['compact_parse']==1 and stats['compact_reads']>=8,stats
        _,out,log=run(exe)
        assert out==output
        if k==1:assert b'KFC3 minor' in log and b'KFC3 major' in log
        else:assert not log
    print('PASS: read-only alias and returned JSON survive both collectors and the canonical assembler.')

