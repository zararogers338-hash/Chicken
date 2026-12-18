"""Check the public heap contract across budgets, native policies and the VM."""
from pathlib import Path
import re, subprocess as sp, os, tempfile, sys
root=Path(__file__).resolve().parents[1]
kun=root/'bin/kun'
vm=root/'seed/egg-system'
with tempfile.TemporaryDirectory() as td:
    d=Path(td)
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
    env.update(KUN_CACHE_DIR=str(d/'cache'),KUN_NATIVE_BACKEND='register')
    def run(*cmd,data=b'',**flags):
        p=sp.run(cmd,cwd=d,env=dict(env,**flags),input=data,capture_output=True,timeout=45)
        assert not p.returncode,(cmd,p.returncode,p.stderr[-900:])
        return p.stdout,p.stderr
    src=d/'snapshot.kun'
    src.write_text((root/'examples/census2911.kun').read_text().replace('exercise(4)','exercise(int(read()))'))
    cvm=d/'test.cvm'
    run(kun,'bytecode',src,cvm)
    steps=(0,1,2,3,4,7,17,32,101,255)
    refs={}
    for pace in steps:
        buf=bytes([pace])
        refs[pace],err=run(vm,cvm,data=buf)
        lines=refs[pace].splitlines()
        assert not err and len(lines)==79 and lines[70:72]==[b'140','白'.encode()]
        for j in [*range(0,70,7),72]:
            blocks,cells,peak,arena,swept,cycles,autos=map(int,lines[j:j+7])
            assert 0<blocks<=cells//6 and cells<=peak and arena>=cells and swept>=0
            assert cycles-autos==(2 if j==72 else 1)
    for i,flags in enumerate([{'KUN_KFC3':'0'},{'KUN_KFC3':'auto'},{'KUN_KFC3':'1'},
            {'KUN_KFC3':'1','KUN_KFC_ADAPT':'off'},{'KUN_KFC3':'1','KUN_KFC3_TRACE':'1'},
            {'KUN_KFC3':'1','KUN_GC_BACKEND':'reference'}]):
        app=d/('stats'+str(i))
        _,log=run(kun,'build','--b29','--opt-stats',src,app,**flags)
        stats=dict(re.findall(rb'(\w+)=(\d+)',log))
        assert not int(stats[b'feedback']) and not int(stats[b'list_alloc_sites'])
        if i!=5: assert stats[b'public_stats']==b'1'
        assert bool(int(stats[b'kfc3_sites']))==(i in (2,3,4))
        for pace in steps:
            output,err=run(app,data=bytes([pace]))
            assert output==refs[pace],(flags,pace,output[:100],refs[pace][:100])
            if i==4:
                assert b'public=1' in err and b'minor' not in err
                if pace==4: assert b'native_mark=1' in err
            else: assert not err
    print('PASS: 7 counters at 11 checkpoints across 10 allocation budgets and 6 native configurations match the VM.')
    # An older template must not interpret the new exact-profile flag.
    chh,_=run(root/'bin/kun-front',data=src.read_bytes())
    feed,_=run(root/'bin/kun-high',data=chh)
    (d/'unit.chh').write_bytes(chh)
    (d/'unit.feed').write_bytes(feed+(root/'view/aviary.feed').read_bytes())
    image=(root/'seed/egg-app').read_bytes()
    marker=b'KFC2911_PUBLIC_V1'
    assert image.count(marker)==1
    (d/'old').write_bytes(image.replace(marker,b'?'*len(marker)))
    native,log=run(sys.executable,'-I','-B',root/'tools/kun_native.py','--b29','--from-feed',
        d/'old',d/'unit.feed','--kun',d/'unit.chh','--stats',KUN_KFC3='1',KUN_KFC3_TRACE='1')
    assert b'kfc3_sites=0 ' in log
    app=d/'legacy';app.write_bytes(native);app.chmod(0o755)
    assert run(app,data=b'\x04')==(refs[4],b'')
    print('PASS: missing public-policy marker selects canonical code before allocation.')
