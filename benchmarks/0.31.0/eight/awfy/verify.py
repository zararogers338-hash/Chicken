"""Independent checks, including additional inputs. Never records timing data."""
from pathlib import Path
import json, os, struct, subprocess as sp
from measure import root, work, cpu, spec

sizes={
    'Mandelbrot':[1,30,50,80,130,220,370,500,600,750,1000,1700,2800],
    'CD':[2,10,100,200,250,500,1000],
    'Havlak':[1,15,150,1500,15000],
    'NBody':[1,1000,2500,6000,15000,40000],
    'DeltaBlue':[1,10,100,500,1000,5000],
}
sanopts=['-std=gnu11','-g','-O1','-fno-omit-frame-pointer','-no-pie',
         '-fsanitize=address,undefined','-fno-sanitize-recover=all',
         '-ffp-contract=off']
for main,exe in [('driver','cbench-check'),('extra','cmore-check')]:
    sp.run(['gcc',*sanopts,root/'c'/f'{main}.c','-lm','-o',work/exe],check=True)
def run(cmd, request):
    result=sp.run(['taskset','-c',cpu,*cmd],cwd=work,input=request,
                  capture_output=True,timeout=60)
    if result.returncode or result.stderr:
        raise ValueError((cmd,result.returncode,result.stdout[:200],result.stderr[:800]))
    return [int(x) for x in result.stdout.splitlines()]

rows=[]
for name,base,_,signature in spec:
    inputs=sizes.get(name,[base])
    target='cmore' if name in ('DeltaBlue','Havlak','Json') else 'cbench'
    binary=b''.join(struct.pack('>BH',1,n) for n in inputs)+b'\0'
    ref=run(['node',root/'js-run.cjs',name],binary)
    assert len(ref)==len(inputs) and ref[inputs.index(base)]==signature
    outputs={'v8':ref}
    for key,cmd in [('kun',[work/name]),('c',[work/target,name]),
                    ('c_asan_ubsan',[work/(target+'-check'),name])]:
        got=run(cmd,binary)
        if got!=ref:raise ValueError((name,key,inputs,got,ref))
        outputs[key]=got
    rows.append(dict(name=name,inputs=inputs,signatures=outputs))
    print(name,len(inputs),'passed',flush=True)
(root/'raw/cross-check.json').write_text(json.dumps(
    dict(sanitizer_options=sanopts,cases=rows),indent=2)+'\n')
print('Verified',sum(len(r['inputs']) for r in rows),'workload-size combinations')
