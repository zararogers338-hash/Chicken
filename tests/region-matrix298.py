"""Differential pressure across single and split retained arrays, seed 29802."""
from pathlib import Path
import os,random,subprocess as sp,tempfile

root=Path(__file__).resolve().parents[1]
kun=root/"bin/kun"
vm=root/"seed/egg-system"
rng=random.Random(29802)
packets=[bytes((rng.randrange(256),rng.choice([1,3,4,5,7,11,17,31,61,122,151,199,253]),
                rng.choice([0,1,2,3,4,5,6,11,12,13,21]),rng.randrange(256))) for _ in range(128)]

with tempfile.TemporaryDirectory() as temp:
    d=Path(temp)
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
    env.update(KUN_CACHE_DIR=str(d/'cache'),KUN_NATIVE_BACKEND='register')
    def call(cmd,data=b""):
        p=sp.run(cmd,input=data,env=env,cwd=d,timeout=30,capture_output=True)
        assert not p.returncode,(data,cmd,p.returncode,p.stderr[-200:])
        return p.stdout,p.stderr
    for name in ("large-gap298","split-gap298"):
        src=root/"tests"/(name+".kun")
        call([kun,"bytecode",src,d/(name+".cvm")])
        env['KUN_KFC3']="1"
        _,stats=call([kun,"build","--b29","--opt-stats",src,d/name])
        assert b"kfc=3.0" in stats and b"policy_v12=1" in stats
        for packet in packets:
            reference=call([vm,d/(name+".cvm")],packet)
            assert call([d/name],packet)==reference,(name,packet)
    print("PASS: 256 high-pressure programs with split and single live arrays, full output vs VM.")
