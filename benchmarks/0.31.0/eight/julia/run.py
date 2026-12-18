#!/usr/bin/env python3
"""Run deterministic ports of JuliaLang/Microbenchmarks in fresh processes."""
from pathlib import Path
import hashlib, json, math, os, shutil, statistics, subprocess as sp, sys, tempfile, time
BASE=Path(__file__).resolve().parent
KUN=os.getenv('KUN') or shutil.which('kun')
NODE=os.getenv('NODE') or shutil.which('node')
LANGS=['kun','v8','c']
SPEC={
 'recursion_fibonacci': (bytes([20])*1000,'fib(20) × 1,000','full','每次从输入读递归深度，累计 6,765,000'),
 'parse_integers': (b'\x0b','100,000 × uint32','adapted','固定随机串流，十六进制格式化与解析，逐个往返验证'),
 'print_to_file': (b'','100,000 lines','full','标准输出重定向到 /dev/null，另跑完整输出核对每字节'),
 'userfunc_mandelbrot': (bytes([80])*1000,'26×21 × 80 max × 1,000 grids','full','实虚部分开，每张网格的迭代数之和为 14,791'),
 'recursion_quicksort': (b'\x0b','5,000 × 100 arrays','adapted','确定性随机数，自写快速排序，检测逆序和顺序敏感校验和'),
 'iteration_pi_sum': (bytes([100])*500,'500 × 10,000','full','保留每一轮求和结果，前后共五百万项'),
 'matrix_statistics': (b'\x0b','1,000 × 4 matrices of 5×5','adapted','极坐标法产生高斯样本，计算两组迹的样本变异系数'),
 'matrix_multiply': ((1000).to_bytes(2,'big'),'1,000×1,000','adapted','250 方块逐块生成随机输入，十亿次乘加，核验中心与全矩阵和'),
}
def validate(name,output):
    if name=='print_to_file':
        expected=b''.join(f'{i} {i+1}\n'.encode() for i in range(1,100001))
        assert output==expected, (len(output),len(expected))
        return {'bytes':len(output),'sha256':hashlib.sha256(output).hexdigest()}
    x=list(map(float,output.split()))
    assert x and all(map(math.isfinite,x)),x
    if name=='recursion_fibonacci':assert x==[6765000]
    elif name=='userfunc_mandelbrot':assert x==[14791000]
    elif name=='iteration_pi_sum':
        assert len(x)==2 and abs(x[0]-1.644834071848065)<1e-12
        assert abs(x[1]-x[0]*500)<1e-9
    elif name=='recursion_quicksort':assert len(x)==2 and x[0]==0
    elif name=='parse_integers':
        seed=11
        total=0
        for _ in range(100000):
            seed=(seed*1664525+1013904223)%2**32
            total+=int(format(seed,'x'),16)
        assert x==[total]
    elif name=='matrix_statistics':assert len(x)==2 and all(.5<u<1 for u in x),x
    elif name=='matrix_multiply':assert len(x)==2 and x[0]>0 and x[1]>0
    return x
def execute(name,work,rounds,cpu):
    src,scale,kind,note=SPEC[name]
    apps={'kun':[str(work/name)],'v8':[NODE,str(BASE/(name+'.js'))],'c':[str(work/(name+'.bin'))]}
    build=[ [KUN,'build','--b29','--opt-stats',str(BASE/(name+'.kun')),apps['kun'][0]],
            ['gcc','-O3','-march=native','-ffp-contract=off',str(BASE/(name+'.c')),'-o',apps['c'][0],'-lm'] ]
    log=[]
    for cmd in build:
        p=sp.run(cmd,cwd=work,capture_output=True,text=True)
        if p.returncode:raise RuntimeError((cmd,p.stderr[-1200:]))
        log.append(p.stdout+p.stderr)
    seen=None
    records=[]
    for r in range(rounds):
        for lang in LANGS[r%3:]+LANGS[:r%3]:
            sink=sp.DEVNULL if name=='print_to_file' else sp.PIPE
            t=time.perf_counter_ns()
            p=sp.run(apps[lang],cwd=work,input=src,stdout=sink,stderr=sp.PIPE,timeout=180)
            ms=(time.perf_counter_ns()-t)/1e6
            assert not p.returncode, (lang,name,p.stderr[-800:])
            raw=p.stdout
            if sink==sp.DEVNULL:
                raw=sp.run(apps[lang],cwd=work,input=src,capture_output=True,timeout=180,check=True).stdout
            answer=validate(name,raw)
            print(name,r+1,lang,round(ms,4),str(answer)[:80],flush=True)
            if seen is not None and answer!=seen:
                assert name in ('matrix_multiply','iteration_pi_sum','recursion_quicksort','matrix_statistics')
                assert len(seen)==len(answer) and all(math.isclose(u,v,rel_tol=1e-12,abs_tol=1e-12) for u,v in zip(seen,answer)),(seen,answer)
            seen=answer if seen is None else seen
            records.append(dict(lang=lang,round=r+1,elapsed_ms=ms,answer=answer,stderr=p.stderr.decode()))
    row=dict(name=name,kind=kind,scale=scale,note=note,verified=True,rounds=rounds)
    for lang in LANGS:
        row[lang+'_ms']=statistics.median(x['elapsed_ms'] for x in records if x['lang']==lang)
    info=dict(cpu=cpu,row=row,build_log=log,samples=records)
    return info
def main():
    cpu=int(os.environ.get('CPU','10'))
    os.sched_setaffinity(0,{cpu})
    test='--smoke' in sys.argv
    out=BASE/'raw'
    if not test:out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp)
        os.environ['KUN_CACHE_DIR']=str(work/'cache')
        for name in SPEC:
            result=execute(name,work,1 if test else 5,cpu)
            if not test:
                (out/(name+'.json')).write_text(json.dumps(result,indent=2,ensure_ascii=False))
    if not test:
        rows=[json.loads((out/(name+'.json')).read_text())['row'] for name in SPEC]
        (BASE/'results.json').write_text(json.dumps(rows,indent=2,ensure_ascii=False)+'\n')
if __name__=='__main__':main()
