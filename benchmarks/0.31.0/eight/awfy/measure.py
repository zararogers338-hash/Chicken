"""Persistent processes, same binary request, one integer response per sample."""
from pathlib import Path
import os,sys,time,json,subprocess as sp,statistics,select,struct,hashlib
root=Path(__file__).resolve().parent
os.chdir(root)
work=Path(os.environ["TMPDIR"])/'awfy'
ref=Path(os.environ.get('REF',str(work.parent/'ref'))).resolve()
os.environ['REF']=str(ref)
cpu=os.getenv("CPU","2")
warm=4
rounds=7
# name, upstream innerIterations, invocations per request, signature
spec=[
 ('Bounce',1,128,1331),('List',1,18,10),('Permute',1,48,720),
 ('Queens',1,80,20884),('Sieve',1,200,669),('Storage',1,18,5461),
 ('Towers',1,35,8191),('Mandelbrot',220,2,639352),('NBody',1000,5,-169087605),
 ('Json',1,24,156),('Richards',1,3,1),('CD',100,1,4305),
 ('DeltaBlue',100,10,1),('Havlak',1,1,16055213)]
def measure(name,n,reps,expect,engine,cmd):
    payload=struct.pack('>BH',reps,n)
    process=sp.Popen(['taskset','-c',cpu,*cmd],cwd=work,stdin=sp.PIPE,
                     stdout=sp.PIPE,bufsize=0)
    samples=[]
    try:
        for i in range(warm+rounds):
            start=time.perf_counter_ns()
            process.stdin.write(payload)
            if not select.select([process.stdout],[],[],40)[0]:raise TimeoutError(name)
            output=process.stdout.readline()
            elapsed=time.perf_counter_ns()-start
            if output.strip()!=str(expect*reps).encode():
                raise ValueError((name,engine,i,expect*reps,output,process.poll()))
            samples.append([elapsed,int(output)])
        process.stdin.write(b'\0')
        assert process.wait(timeout=2)==0
    finally:
        if process.poll() is None:process.kill();process.wait()
    med=statistics.median(x[0] for x in samples[warm:])/(1_000_000*reps)
    raw=dict(name=name,size=n,batch=reps,expected=expect,cpu=cpu,warmups=warm,
             measured=rounds,engine=engine,median_ms=med,ns_and_output=samples)
    (root/'raw'/f'{name}.{engine}.json').write_text(json.dumps(raw,indent=2)+'\n')
    print(name,engine,med,flush=True)
if __name__=='__main__':
    engines=os.getenv("ENGINES","v8 kun c").split()
    for name,n,reps,exp in spec:
        if len(sys.argv)>1 and name not in sys.argv[1:]:continue
        cmds={'v8':['node',root/'js-run.cjs',name],'kun':[work/name],'c':[work/'cbench',name]}
        for e in engines:
            if e=='c' and name in ('Json','DeltaBlue','Havlak'):cmds[e][0]=work/'cmore'
            if e!='v8' and not cmds[e][0].exists():raise FileNotFoundError(cmds[e][0])
            measure(name,n,reps,exp,e,cmds[e])
