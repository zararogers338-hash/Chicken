"""Vary the order, collection budget and starting coop. Check every histogram cell."""
from pathlib import Path
from collections import Counter
from tempfile import TemporaryDirectory
import os, subprocess as sp, re, random

root=Path(__file__).resolve().parents[1]
kun=root/'bin/kun'
cases=random.Random(29101218).sample(range(1,256),16)
with TemporaryDirectory() as tmp:
    d=Path(tmp)
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
    env.update(KUN_CACHE_DIR=str(d/'cache'),KUN_NATIVE_BACKEND='register')
    def run(*cmd,data=b'',**flags):
        p=sp.run(cmd,input=data,env=dict(env,**flags),capture_output=True,cwd=d,timeout=90)
        assert not p.returncode,(cmd,data,p.returncode,p.stderr[-700:])
        return p.stdout,p.stderr
    src=root/'examples/flock2910.kun'
    for original in [True,False]:
        path=d/'worker.kun'
        code=src.read_text()
        if not original:
            code=code.replace('    kfc()','    let t = int(read())\n    gcstep(t+7)\n    kfc()')
            code=code.replace('73*i+31','t*i+3*t')
            code=code.replace('total = total+n','println(n)\n        total = total+n')
        path.write_text(code)
        cvm=d/('test'+str(original)+'.cvm')
        run(kun,'bytecode',path,cvm)
        apps=[]
        for mode,backend in [('0','index'),('1','index'),('auto','index'),('1','legacy')]:
            app=d/(mode+backend+str(original))
            _,log=run(kun,'build','--b29','--opt-stats',path,app,
                      KUN_KFC3=mode,KUN_MAP_BACKEND=backend)
            stats=dict(re.findall(rb'(\w+)=(\d+)',log))
            assert int(stats[b'map_index_sites'])==(backend=='index')
            assert bool(int(stats[b'feedback']))==(mode!='0')
            apps.append(app)
        for t in [0] if original else cases:
            data=b'' if original else bytes([t])
            if original: expected=b'257\n4096\n16\n'
            else:
                count=Counter((t*i+3*t)%257 for i in range(4096))
                numbers=[count[j] for j in range(257)]+[len(count),sum(count.values()),count[31]]
                expected=(''.join(str(n)+'\n' for n in numbers)).encode()
            assert run(root/'seed/egg-system',cvm,data=data)==(expected,b'')
            for app in apps: assert run(app,data=data)==(expected,b''),(app,t)
    print('PASS: flock example and 16 input schedules, 4112 individual counts vs Python and VM across 4 native modes.')
