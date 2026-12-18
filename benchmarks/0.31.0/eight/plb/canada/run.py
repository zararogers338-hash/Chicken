#!/usr/bin/env python3
"""PLB canada 15. Projection, digests and full equality checks are outside timing."""
from pathlib import Path
import os, json, hashlib, math, shutil, statistics, subprocess as sp, tempfile, time
ROOT=Path(__file__).resolve().parent
NODE=os.getenv('NODE') or shutil.which('node')
KUN=os.getenv('KUN') or shutil.which('kun')
CPU=int(os.getenv('CPU','10'))
SOURCE='f83b3b354030d5dd58740c68ac4fecef64cb730a0d12a90362a7f23077f50d78'
HASH0='07fd9a46e2a508c189b6657d6576431c'
HASH3='8ba0fc0ddba86f9a3b96c91b6f0ce143'
HASH15='52787d05e9398dc8a207d2eef7d3c0d5'
def md5(data):
    return hashlib.md5(data,usedforsecurity=False).hexdigest()
def many(single,n):
    return b'['+b','.join([single]*n)+b']'
def check(path,source,canonical):
    raw=path.read_bytes()
    single,array=raw.splitlines()
    assert json.loads(single)==source
    assert array==many(single,15)
    # Reserialize just the single object in V8, then verify the array digest
    # using the proved byte-for-byte identity of all fifteen components.
    normalized=sp.check_output([NODE,'-e',
        "process.stdout.write(JSON.stringify(JSON.parse(require('fs').readFileSync(0,'utf8'))))"],input=single)
    assert normalized==canonical
    assert md5(normalized)==HASH0 and md5(many(normalized,15))==HASH15
    return dict(length=len(raw),sha256=hashlib.sha256(raw).hexdigest(),
                md5=[md5(single),md5(array)],normalized=[HASH0,HASH15])
def main():
    os.sched_setaffinity(0,{CPU})
    raw=(ROOT/'canada.json').read_bytes()
    assert hashlib.sha256(raw).hexdigest()==SOURCE
    original=json.loads(raw)
    rings=original['features'][0]['geometry']['coordinates']
    assert len(rings)==480 and sum(map(len,rings))==55563
    canonical=sp.check_output([NODE,'-e',
        "process.stdout.write(JSON.stringify(JSON.parse(require('fs').readFileSync(0,'utf8'))))"],input=raw)
    assert md5(canonical)==HASH0 and md5(many(canonical,3))==HASH3
    assert md5(many(canonical,15))==HASH15
    samples=[]
    with tempfile.TemporaryDirectory() as tmp:
        base=Path(tmp)
        os.environ['KUN_CACHE_DIR']=str(base/'cache')
        cmds={'kun':[str(base/'canada-k')],'v8':[NODE,str(ROOT/'canada.js')],'c':[str(base/'canada-c')]}
        built=sp.run([KUN,'build','--b29','--opt-stats',str(ROOT/'canada.kun'),cmds['kun'][0]],capture_output=True,cwd=base,text=True)
        if built.returncode:raise RuntimeError(built.stderr[-1200:])
        sp.run(['gcc','-O3','-march=native','-ffp-contract=off',str(ROOT/'canada.c'),'-l:libjson-c.so.5','-o',cmds['c'][0]],check=True)
        langs=list(cmds)
        for t in range(3):
            for lang in langs[t:]+langs[:t]:
                out=base/'out'
                stat=base/'mem'
                with out.open('wb') as sink:
                    start=time.perf_counter_ns()
                    p=sp.run(['/usr/bin/time','-o',str(stat),'-f','%M']+cmds[lang],cwd=ROOT,
                             stdout=sink,stdin=sp.DEVNULL,stderr=sp.PIPE,timeout=120)
                    ms=(time.perf_counter_ns()-start)/1e6
                assert not p.returncode and not p.stderr, (lang,p.returncode,p.stderr[:256])
                datum=dict(lang=lang,trial=t+1,elapsed_ms=ms,peak_kib=int(stat.read_text()),**check(out,original,canonical))
                print(lang,t+1,round(ms,3),datum['peak_kib'],datum['length'],flush=True)
                samples.append(datum)
    row=dict(name='json-serde',scale='canada 15',kind='adapted',verified=True,rounds=3,
             note='PLB 原始文件。单个对象及 15 份数组逐次解析并序列化。Kun 分块，三方流式输出，计时外校验规范化 MD5。')
    for lang in langs:
        group=[s for s in samples if s['lang']==lang]
        row[lang+'_ms']=statistics.median(s['elapsed_ms'] for s in group)
        row[lang+'_kib']=statistics.median(s['peak_kib'] for s in group)
    data=dict(row=row,cpu=CPU,source_sha256=SOURCE,source_bytes=len(raw),samples=samples,compile_log=built.stdout+built.stderr)
    (ROOT/'raw.json').write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n')
    (ROOT/'results.json').write_text(json.dumps([row],indent=2,ensure_ascii=False)+'\n')
if __name__=='__main__':main()
