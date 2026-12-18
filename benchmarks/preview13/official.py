"""Run the unmodified PolyBench/C 4.2.1 beta programs using the suite's MEDIUM configuration."""
from pathlib import Path
import os,sys,subprocess as sp,tempfile,statistics,time,json,argparse,platform,concurrent.futures
sys.path.insert(0,str(Path(__file__).resolve().parent))
from reference import FILES,UTIL,DETAILS,digest,verify
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument('--cpu',type=int,default=6)
ap.add_argument('--out',required=True,type=Path)
args=ap.parse_args()
if args.out.exists() or args.cpu not in os.sched_getaffinity(0): ap.error('choose a fresh output path and an available CPU')
verify()
env={k:v for k,v in os.environ.items() if not k.startswith(('OMP_','GOMP_'))}
env.update(LC_ALL='C')
base=['-std=gnu11','-march=native','-ffp-contract=off','-DMEDIUM_DATASET']
def prepare(case):
    src=FILES[case]
    def compile_at(suffix,options):
        program=d/(case+suffix)
        sp.run(['gcc',*base,*options,'-I'+str(UTIL),'-I'+str(src.parent),UTIL/'polybench.c',src,'-lm','-o',program],cwd=d,env=env,timeout=60,check=True)
        return program
    binary=compile_at('.time',['-O3','-DPOLYBENCH_TIME'])
    outputs=[]
    for opt in ['-O0','-O3']:
        check=compile_at(opt,[opt,'-DPOLYBENCH_DUMP_ARRAYS'])
        buf=sp.run([check],env=env,cwd=d,capture_output=True,check=True,timeout=80).stderr
        assert b'BEGIN DUMP_ARRAYS' in buf and b'END   DUMP_ARRAYS' in buf
        assert b'nan' not in buf.lower() and b'inf' not in buf.lower(),case
        outputs.append(digest(buf))
    assert outputs[0]==outputs[1],(case,outputs)
    return case,dict(dump_sha256=outputs[0],dump_matches_O0=True,datatype=DETAILS[case]['datatype'],
                     shape=DETAILS[case]['MEDIUM'],params=DETAILS[case]['params'],group=DETAILS[case]['category'],
                     binary_sha256=digest(binary.read_bytes()),accepted=[],rejected=[])
with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp)
    with concurrent.futures.ThreadPoolExecutor(4) as pool: checked=dict(pool.map(prepare,FILES))
    os.sched_setaffinity(0,{args.cpu})
    report=dict(suite='PolyBench/C 4.2.1 beta',dataset='MEDIUM',cpu=args.cpu,rounds=5,
                compiler=sp.check_output(['gcc','--version'],text=True).splitlines()[0],
                platform=platform.platform(),flags=base+['-O3','-DPOLYBENCH_TIME'],cases=checked)
    for case,r in checked.items():
        for attempt in range(12):
            t0=time.monotonic_ns()
            w0=time.time_ns()
            proc=sp.run([d/(case+'.time')],cwd=d,env=env,capture_output=True,check=True,timeout=45)
            wall=time.time_ns()-w0
            mono=time.monotonic_ns()-t0
            raw=proc.stdout.decode().strip()
            elapsed=float(raw)
            row=dict(raw_s=raw,process_ms=mono/1e6,clock_shift_ms=(wall-mono)/1e6)
            assert not proc.stderr,proc.stderr
            if elapsed<=0 or abs(wall-mono)>500000 or elapsed>mono/1e9:
                r['rejected'].append(row)
                continue
            r['accepted'].append(row)
            if len(r['accepted'])==5:break
        ts=[1000*float(x['raw_s']) for x in r['accepted']]
        assert len(ts)==5,case
        kept=sorted(ts)[1:-1]
        mean=statistics.mean(kept)
        dev=max(abs(t-mean) for t in kept)/mean
        r.update(times_ms=ts,trimmed_mean_ms=mean,median_ms=statistics.median(ts),max_deviation_pct=100*dev,stable=dev<0.05)
        print(case,round(mean,6),round(dev*100,3),'OK' if dev<.05 else 'noisy',flush=True)
report['verified']=len(report['cases'])==30
with args.out.open('x') as f:json.dump(report,f,indent=2,allow_nan=False)
