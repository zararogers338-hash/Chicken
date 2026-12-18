#!/usr/bin/env python3
"""Independent schedule oracle, seeded CSV cases, VM and standalone ELF."""
from pathlib import Path
import csv,datetime as dt,io,itertools,os,random,statistics,subprocess as sp,tempfile,time
ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/'examples/planner2918.kun'
HEADER=('姓名','日期','开始','结束','岗位')
rng=random.Random(29181218)

def encode(rows,header=HEADER,bom=False):
    text=io.StringIO(newline='')
    w=csv.writer(text)
    w.writerow(header)
    w.writerows(rows)
    return text.getvalue().encode('utf-8-sig' if bom else 'utf-8')

def oracle(rows):
    staff={}
    for row,cols in enumerate(rows,2):
        name,date,start,end,label=map(str.strip,cols)
        d=dt.date.fromisoformat(date)
        a=dt.datetime.combine(d,dt.time.fromisoformat(start))
        b=dt.datetime.combine(d,dt.time.fromisoformat(end))
        if b<a:b+=dt.timedelta(days=1)
        item=f'第{row}条 {date} {start}–{"次日" if b.date()!=d else ""}{end} {label}'
        staff.setdefault(name,[]).append((a,b,row,item))
    lines=[];pairs=0
    minute=dt.timedelta(minutes=1)
    for name,shifts in staff.items():
        # Exhaustive pairs, including same starts and arbitrary containment.
        clashes=[]
        for x,y in itertools.combinations(shifts,2):
            a,b=sorted((x,y),key=lambda q:(q[0],q[2]))
            overlap=(min(a[1],b[1])-max(a[0],b[0]))//minute
            if overlap>0:
                clashes.append((a[0],a[2],b[0],b[2],f'冲突 | {name} | {a[3]} 与 {b[3]} | 重叠 {overlap} 分钟'))
        lines.extend(t[-1] for t in sorted(clashes))
        pairs+=len(clashes)
        # Independent sweep of +1/-1 events for union duration.
        events=sorted((stamp,delta) for a,b,_,_ in shifts for stamp,delta in ((a,1),(b,-1)))
        prior=events[0][0]
        active=net=0
        for stamp,delta in events:
            if active:net+=(stamp-prior)//minute
            active+=delta
            prior=stamp
        total=sum((b-a)//minute for a,b,_,_ in shifts)
        lines.append(f'汇总 | {name} | {len(shifts)} 班 | 排班 {total} 分钟 | 去重 {net} 分钟')
    lines.append(f'合计 | {len(staff)} 人 | {len(rows)} 班 | {pairs} 对冲突')
    return int(pairs>0),('\n'.join(lines)+'\n').encode()

def hhmm(value):
    return f'{value//60:02}:{value%60:02}'

def main(d):
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
    env['KUN_CACHE_DIR']=str(d/'cache')
    def run(*args):
        return sp.run(args,env=env,cwd=d,capture_output=True,timeout=90)
    kun=ROOT/'bin/kun'
    for args in [('bytecode',SRC,d/'app.cvm'),('build','--b29',SRC,d/'app')]:
        res=run(kun,*args)
        assert res.returncode==0,res.stderr[-600:]
    engines=[(ROOT/'seed/egg-system',d/'app.cvm'),(d/'app',)]
    path=d/'中文 排班.csv'
    def check(args,rc,expected=None,contains=None):
        got=[]
        for engine in engines:
            p=run(*engine,*args)
            assert p.returncode==rc,(engine,p.returncode,p.stdout[:260],p.stderr[:260])
            assert not p.stderr,p.stderr
            if expected is not None:assert p.stdout==expected,(p.stdout[:240],expected[:240])
            if contains:assert contains.encode() in p.stdout,p.stdout
            got.append(p.stdout)
        assert got[0]==got[1]
    check([],64,contains='用法')
    check([path],66,contains='无法打开文件')
    sample=SRC.with_suffix('.csv')
    check([sample],1,SRC.with_suffix('.expected').read_bytes())
    with sample.open(encoding='utf8',newline='') as f:
        assert oracle(list(csv.reader(f))[1:])==(1,SRC.with_suffix('.expected').read_bytes())
    crossing=[('张一','2024-02-29','23:00','03:00','晚班'),
              ('张一','2024-03-01','02:00','03:00','短班'),
              ('张一','2024-03-01','02:00','04:00','中班'),
              ('张一','2024-03-01','04:00','08:00','早班')]
    cases=[crossing,crossing[:1],crossing[::-1]]
    for count in [7,19,64,65,128,129,193,271]:
        rows=[]
        for j in range(count):
            a=rng.randrange(1440)
            b=(a+rng.randrange(1,721))%1440
            day=dt.date(2024,2,26)+dt.timedelta(days=rng.randrange(7))
            rows.append((rng.choice(['小方',' 路遥 ','老周','Léa','苏禾']),str(day),hhmm(a),hhmm(b),
                         rng.choice(['夜巡','社区,一楼','接待"乙"','值班室'])))
        rng.shuffle(rows)
        cases.append(rows)
    for i,rows in enumerate(cases):
        path.write_bytes(encode(rows,HEADER if i%2==0 else (*HEADER[:4],'地点'),i%3==0))
        check([path],*oracle(rows))
    invalid=[(b'','缺少表头'),(encode([]),'缺少班次'),(encode([],['错']*5),'请按'),
             (encode([['陈','2026-01-01']]),'五列'),
             (encode([])+b'"broken','错误'),(encode([])+b'\xff,0,0,0,A\n','错误')]
    base=['王芳','2024-02-29','20:00','22:00','一组']
    for col,val,why in [(0,'   ','姓名'),(1,'2023-02-29','日期'),(1,'2024/02/29','日期'),
                        (1,'2025-1-1','日期'),(2,'24:00','开始'),(3,'21:60','结束'),
                        (2,'8:00','开始'),(3,'20:00','相同'),(4,'','岗位'),(4,'a\nb','控制')]:
        row=base.copy();row[col]=val
        invalid.append((encode([base]*rng.randrange(1,8)+[row]),why))
    for _ in range(8):
        row=base.copy();row[2]=f'{rng.randrange(24,100)}:{rng.randrange(60):02}'
        invalid.append((encode([base]*rng.randrange(6)+[row]),'开始'))
    for bad,why in invalid:
        path.write_bytes(bad);check([path],65,contains=why)
    print(f'PASS sample, usage, missing file, {len(cases)} valid inputs and {len(invalid)} malformed inputs')
    rows=[(f'同事{i%100:03}',str(dt.date(2025,1,1)+dt.timedelta(days=i//100)),'08:15','16:45','服务中心') for i in range(10000)]
    rng.shuffle(rows)
    path.write_bytes(encode(rows))
    expected=oracle(rows)
    for engine in engines:
        samples=[]
        for _ in range(3):
            t=time.perf_counter_ns()
            result=run(*engine,path)
            samples.append((time.perf_counter_ns()-t)/1e9)
            assert (result.returncode,result.stdout)==expected and not result.stderr
        med=statistics.median(samples)
        print(f'PASS {engine[0].name}: 10000 rows, {path.stat().st_size} bytes, {med:.6f} s median, {10000/med:,.0f} shifts/s')
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:main(Path(tmp))
