"""Run the shipment example with individual capabilities removed and optionally a real P11 template."""
from pathlib import Path
import argparse, itertools, os, re, subprocess as sp, sys, tempfile
root=Path(__file__).resolve().parents[1]
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument('--old',type=Path)
args=ap.parse_args()
with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp)
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
    env.update(KUN_CACHE_DIR=str(d/'cache'),KUN_NATIVE_BACKEND='register')
    def call(*cmd,data=b''):
        p=sp.run(cmd,cwd=d,env=env,input=data,capture_output=True,timeout=40)
        assert p.returncode==0,(cmd,p.returncode,p.stderr[-500:])
        return p.stdout,p.stderr
    src=root/'examples/ledger2912.kun'
    call(root/'bin/kun','bytecode',src,d/'demo.cvm')
    oracle=call(root/'seed/egg-system',d/'demo.cvm')
    assert oracle==(b'100\n9000\n9100\n',b'')
    chh=call(root/'bin/kun-front',data=src.read_bytes())[0]
    feed=call(root/'bin/kun-high',data=chh)[0]+(root/'view/aviary.feed').read_bytes()
    (d/'unit.chh').write_bytes(chh)
    (d/'unit.feed').write_bytes(feed)
    def check(runtime,quick,retain,policy):
        (d/'template').write_bytes(runtime)
        elf,log=call(sys.executable,'-I','-B',root/'tools/kun_native.py','--b29','--from-feed',
                     d/'template',d/'unit.feed','--kun',d/'unit.chh','--stats')
        stats=dict(re.findall(rb'(\w+)=(\d+)',log))
        assert bool(int(stats[b'json_quick_sites']))==bool(quick)
        assert bool(int(stats[b'json_retain_sites']))==bool(retain)
        assert bool(int(stats[b'policy_v12']))==bool(policy)
        assert bool(int(stats[b'json_fused_reads']))==bool(quick)
        app=d/'demo'
        app.write_bytes(elf)
        app.chmod(0o755)
        assert call(app)==oracle
    for flags in itertools.product((0,1),repeat=3):
        image=(root/'seed/egg-app').read_bytes()
        for enabled,marker in zip(flags,(b'KUN2912_QUICK_V1',b'KUN2912_RETAIN_V1',b'KFC2912_ALLOCATION_V1')):
            assert image.count(marker)==1
            if not enabled: image=image.replace(marker,b'?'*len(marker))
        check(image,*flags)
    print('PASS: 8 independent runtime marker combinations preserve 3000 updates, retained values and error-free VM output.')
    if args.old:
        old=args.old.resolve()
        assert b'0.29.0-preview.11 ' in call(old/'bin/kun','--version')[0]
        check((old/'seed/egg-app').read_bytes(),0,0,0)
        print('PASS: Preview 12 code generator executed the ledger with the unmodified Preview 11 runtime template.')
