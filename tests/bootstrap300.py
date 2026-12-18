"""Check self-hosted CHN3 selection against the VM and exercise the no-Python driver."""
from pathlib import Path
import hashlib, os, random, shutil, struct, subprocess as sp, tempfile
root=Path(__file__).resolve().parents[1]
kun=root/'bin/kun'
worker=root/'bin/kun-chn3'
env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
def cmd(*args,packet=b'',ok=True):
    r=sp.run(args,cwd=w,input=packet,env=env,capture_output=True,timeout=90)
    if ok:assert r.returncode==0,(args,r.returncode,r.stderr[:300])
    return r
def image(inst):
    return b'CHV1'+b''.join(struct.pack('<BI',op,arg) for op,arg in inst)
def check(inst):
    program=image(inst)
    (w/'result').write_bytes(program)
    cmd(root/'libexec/kun-chn3-link',root,root/'bin',w)
    exe=w/'native'
    exe.chmod(0o755)
    assert exe.read_bytes().endswith(b'CHN3')
    a=cmd(root/'seed/egg-system',w/'result',ok=False)
    b=cmd(exe,ok=False)
    assert a.returncode>=0 and (a.returncode,a.stdout,a.stderr)==(b.returncode,b.stdout,b.stderr),(inst[:10],a.returncode,b.returncode,a.stderr[:150],b.stderr[:150])
with tempfile.TemporaryDirectory() as tmp:
    w=Path(tmp)
    deps=w/'host';deps.mkdir()
    for t in 'sh as objcopy cat wc ln mkdir mktemp cp mv chmod rm cmp grep dirname sed awk sha256sum'.split():
        (deps/t).symlink_to(shutil.which(t))
    env.update(PATH=str(deps),KUN_CACHE_DIR=str(w/'cache'))
    assert not shutil.which('python3',path=env['PATH'])
    # 1,200 deterministic, independent sequences, with both fused and
    # ordinary literal paths. Integer errors and branches are tested separately.
    rng=random.Random(3001218)
    for block in range(12):
        inst=[]
        for z in range(100):
            a,b=rng.randrange(1<<32),rng.randrange(1<<32)
            op=rng.choice([21,22,23,26,27,61,62,63,67])
            inst.extend([(16,a),(16,b),(op,0),(34,0),(18,201),(35,0),(17,201),(36,0),(16,10),(33,0)])
        check(inst+[(37,0)])
    # Jump to the instruction following a fused literal; call/return PCs
    # must work through the original VM path as well.
    check([(16,3),(16,7),(28,4),(16,4),(21,0),(36,0),(37,0)])
    check([(30,3),(36,0),(37,0),(16,41),(16,1),(62,0),(31,0)])
    for k in (18,21,29,31,34,35,62,67):check([(k,0),(37,0)])
    check([(16,0xffffffff),(16,0xffffffff),(64,0),(37,0)])
    check([(16,99),(16,0),(65,0),(37,0)])
    for seq in [b'',b'CHV1',b'CHV1\x10',image([(0,0)]),image([(17,4194304)]),
                image([(28,1)]),image([(8,0)]),image([(7,0)]),image([(62,1)]),
                image([(46,0)]),image([(40,1024)])]:
        z=cmd(worker,packet=seq,ok=False)
        assert z.returncode==65 and not z.stdout
    for name in ['kun-chn3','kun-feed-opt','kun-ir','kun-egraph']:
        src=root/'src'/(name+'.kun')
        cmd(kun,'build','--bootstrap',src,w/name)
    sample=root/'examples/add.kun'
    env['KUN_BOOTSTRAP_ROOT']=str(w)
    cmd(kun,'build','--bootstrap',sample,w/'hello')
    assert cmd(w/'hello').stdout==b'42\n'
    before=(w/'hello').read_bytes()
    assert cmd(kun,'build','--bootstrap',sample,w/'hello',ok=False).returncode==73
    assert cmd(kun,'build','--b29','--bootstrap',sample,w/'bad',ok=False).returncode==64
    assert not (w/'bad').exists() and (w/'hello').read_bytes()==before
    print('PASS 1200 native/VM arithmetic cases, fused entry, control flow, faults, 11 invalid images, four workers and no Python')
