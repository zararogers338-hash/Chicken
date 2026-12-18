"""Check that the reference-driver change leaves ordinary B-29 images unchanged."""
from pathlib import Path
from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor
import json,os,re,subprocess as sp,tempfile
r=Path(__file__).resolve().parent
P=Path(os.environ['MEASURED_ROOT']).resolve()
F=Path(os.environ['KUN_ROOT']).resolve()
H=Path(os.environ['ORIGINAL_SUITE']).resolve()
digest=lambda b:sha256(b).hexdigest()
work=[]
def add(path,id=None,params=None,raw=None):
    source=(r/path).read_bytes()
    assert source==(H/path).read_bytes(),path
    if path.startswith('awfy/kun/') and not re.search(rb'^fn main\(',source,re.M):
        source+=(r/'awfy/main.inc').read_bytes()
    for key,v in (params or {}).items():source=source.replace(('@'+key+'@').encode(),str(v).encode())
    work.append((path,id or path,source,raw))
for group in ['plb','plb/canada','game/regex','awfy/kun','kostya/extra','julia','plb2']:
    for src in sorted((r/group).glob('*.kun')):
        add(str(src.relative_to(r)))
for group in ['game','kostya','speed','primes']:
    for f in sorted((r/group/'raw').glob('*.json')):
        v=json.loads(f.read_text())
        name=v['row']['name']
        add(group+'/'+name+'.kun',group+'/'+f.stem,v['params'],v)
def verify(item):
    path,key,body,raw=item
    with tempfile.TemporaryDirectory() as tmp:
        w=Path(tmp);src=w/'source.kun'
        src.write_bytes(body)
        results=[]
        for compiler in [P,F,H.parents[2]]:
            env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
            env.update(KUN_CACHE_DIR=str(w/'cache'),KUN_NATIVE_BACKEND='register')
            if compiler in (P,F):env.update(KUN_NATIVE_PASSES='required',KUN_PASS_TRACE='1')
            proc=sp.run([compiler/'bin/kun','build','--b29','--opt-stats','--force',src,w/'demo'],env=env,cwd=w,capture_output=True,timeout=90)
            assert not proc.returncode,(key,proc.stderr[-470:])
            if compiler in (P,F):assert b'Kun pass kun-ir Graph.live native' in proc.stderr and b'Kun pass kun-ir Flow.decode native' in proc.stderr,key
            results.append(digest((w/'demo').read_bytes()))
        stored=None
        if path.startswith('awfy/kun/'):
            stored=json.loads((r/'awfy/raw/environment.json').read_text())['measured_binaries'][Path(path).stem]
        if raw is not None:
            stored=raw['native']['kun']
            assert digest(body) in raw['inputs'].values(),key
        if stored is not None:assert stored==results[1],(key,stored,results)
        else:assert results[0]==results[1],(key,results)
        return {'program':key,'old_build':results[2],'identical_to_030':results[2]==results[1],'template':path,'source_sha256':digest(body),'first_build':results[0],'measured_build':stored or results[0],
                'release_build':results[1],'matched_timing_log':stored is not None,'replaced_after_rebuild':results[0]!=results[1]}
with ThreadPoolExecutor(3) as pool:
    result=list(pool.map(verify,work))
for ext in ('*.c','*.js','*.cjs','*.kun','*.b','*.h'):
    for src in r.rglob(ext):
        path=src.relative_to(r)
        if not (H/path).exists() or src.name=='dashboard-check.cjs':continue
        assert src.read_bytes()==(H/path).read_bytes(),path
print('Replaced',sum(x['replaced_after_rebuild'] for x in result));print(len(result),'pairs rebuilt, all used the verified release image.',sum(x['matched_timing_log'] for x in result),'also matched archived measured ELF digests.')
(r/'image-proof.json').write_text(json.dumps(result,indent=2))
