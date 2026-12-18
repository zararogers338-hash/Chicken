#!/usr/bin/env python3
"""Validate raw records and generate a portable local report. No network access."""
import csv,json,hashlib,math,statistics,sys,os
from pathlib import Path
os.chdir(Path(__file__).resolve().parent)
load=lambda p:json.loads(Path(p).read_text(encoding='utf-8'))
def dump(p,x):Path(p).write_text(json.dumps(x,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
def readraw(p):
    o=load(p)
    r=o['row'].copy()
    assert '0.31.0 ' in o['version'],p
    old=load('reference30-outputs.json')[p]
    for k,items in o['raw'].items():
        if r['name']!='sieve':
            assert all(item['sha256']==old[k] for item in items),(p,k)
    assert len(o['order'])==3*r['rounds']
    for t,a in o['raw'].items():
        assert len(a)==r['rounds'] and min(x['elapsed_ns'] for x in a)>0
        assert statistics.median(x['peak_kib'] for x in a)==r[t+'_kib']
        assert statistics.median(x['elapsed_ns']/1e6 for x in a)==r[t+'_ms']
    entries=sum(o['raw'].values(),[])
    if r['name'] in ('nbody','spectral-norm','matmul'):
        vals=[list(map(float,x['head'].split())) for x in entries]
        assert len({len(a) for a in vals})==1 and all(max(x)-min(x)<5e-9 for x in zip(*vals))
    else:assert len(set(x['sha256'] for x in entries))==1,p
    r['raw']=p
    return r
S={
'plb':('Programming Language Benchmarks','综合算法','https://programming-language-benchmarks.vercel.app/','同一题多档输入分别计，重点看较大参数。整进程计时包含启动，短程序会放大启动成本。'),
'game':('Benchmarks Game','经典计算','https://benchmarksgame-team.pages.debian.net/benchmarksgame/','全套十题，各用较大的性能测试输入。单线程对照，三道耗时较长的题目仅测一轮。'),
'awfy':('Are We Fast Yet?','对象与运行时','https://github.com/smarr/are-we-fast-yet','常驻进程，预热 4 批，测 7 批。时间折算至一次工作负载。查看各题的对象表示与算法适配。'),
'kostya':('Kostya Benchmarks','程序时间与内存','https://github.com/kostya/benchmarks','含两份 Brainfuck 程序。计整进程与峰值 RSS，未扣基线。JSON 内存比较包含流式和整体解析策略的差异。'),
'plb2':('PLB2','基础算法','https://github.com/attractivechaos/plb2','15 皇后、1,500 阶矩阵、4,000 局数独、两组百万区间。峰值 RSS 在独立复测中采集。'),
'julia':('Julia Microbenchmarks','数值与抽象','https://github.com/JuliaLang/Microbenchmarks','采用 Julia 项目的八道工作负载。三方均按完整进程批次计时，未另测 Julia 引擎。峰值 RSS 单独复测。'),
'primes':('PrimeView','质数筛','https://github.com/PlummersSoftwareLLC/Primes','分配新表并筛完 100 万以内的质数，至少 5 秒。表中是每次筛选的摊销毫秒数。'),
'speed':('Speed Comparison','单线程 π','https://github.com/niklas-heer/speed-comparison','顺序累加十亿项莱布尼茨级数。输出的双精度位模式完全一致。这里的十亿是项数，并非圆周率位数。')}
G={'binarytrees':21,'fannkuch-redux':12,'fasta':25000000,'knucleotide':25000000,'mandelbrot':16000,'nbody':50000000,'pidigits':10000,'regex-redux':5000000,'spectral-norm':5500,'reverse-complement':25000000}
PL={'binarytrees':[15,18],'fannkuch-redux':[10,11],'fasta':[250000,2500000],'knucleotide':[250000,2500000],'mandelbrot':[1000,5000],'nbody':[500000,5000000],'pidigits':[4000,8000],'regex-redux':[250000,2500000],'spectral-norm':[2000,4000,8000]}
def game(name,n):
    if name=='regex-redux':
        r=next(x for x in load('game/regex/results.json') if int(x['scale'])==n)
        r.update(scale=f'{n}_in',raw=f'game/regex/raw/{n}.json',rounds=3,kind='adapted')
        t=load(r['raw'])
        assert len(t)==9 and len({i['stdout'] for i in t})==1
        for k in ['kun','v8','c']:assert statistics.median(i['ms'] for i in t if i['lang']==k)==r[k+'_ms']
        return r
    f=f'game/raw/{name}-{n}.json'
    if n==12 and name=='fannkuch-redux' and not Path(f).exists():f='game/raw/fannkuch-redux-repeat-12.json'
    r=readraw(f)
    if name=='binarytrees':
        r.update(kind='adapted',note='深度超过 11 时分批处理子树，只保留一棵 11 层子树。从 0.29 起对不逃逸的临时记录图复制布局并逐字段遍历，减少逐对象分配。三方峰值内存与回收负载不同。')
        a=list(map(int,load(f)['raw']['kun'][0]['head'].split()))
        ref=[2**(n+2)-1]
        for d in range(4,n+1,2):
            count=2**(n-d+4)
            ref.extend([count,d,count*(2**(d+1)-1)])
        assert a==ref+[2**(n+1)-1]
    if name=='fannkuch-redux':
        assert list(map(int,load(f)['raw']['kun'][0]['head'].split()))==[*{10:(73196,38),11:(556355,51),12:(3968050,65)}[n],math.factorial(n)]
        r['note']='逐项遍历所有排列，核对校验和、最大翻转数和排列数。'
    if name=='pidigits':
        r['note']='逐位流式大数算法。输出裸数字，与另一种算法的已知 π 前缀逐位核对。'
        assert load(f)['raw']['kun'][0]['sha256']==hashlib.sha256(Path('game/pi10000.txt').read_bytes()[:n]).hexdigest()
    if name in ['fasta','mandelbrot']:
        r['note']='整块写入，对照完整字节与上次输出指纹。'
    if name=='spectral-norm':r['note']='双精度幂迭代，核对谱范数，最终值误差小于 5×10⁻⁹。'
    return r
gm=[game(k,v) for k,v in G.items()]
shared=[game(k,n) for k,v in PL.items() for n in v]
dump('game/results.json',gm)
dump('game/plb.json',shared)
pl=load('plb/standalone.json')
for r in pl:
    r['rounds']=3
    r['raw']='plb/raw/'+r['name']+'-'+r['scale'].replace(' ','-')+'.json'
    if not Path(r['raw']).exists():r['raw']='plb/standalone.json'
    if r['name']=='json-serde':r['scale']='sample 5000'
if Path('plb/canada/results.json').is_file():
    for r in load('plb/canada/results.json'):
        r.update(raw='plb/canada/raw.json',scale='canada 15')
        pl.append(r)
pl+=shared
dump('plb/results.json',pl)
ko=[]
for case,title in [('bench.b','Brainfuck · bench.b'),('mandel.b','Brainfuck · mandel.b'),('fresh','Base64'),('matmul','matmul')]:
    item=readraw('kostya/raw/'+case+'.json')
    item['name']=title
    ko.append(item)
ko+=load('kostya/extra/results.json')
dump('kostya/results.json',ko)
target=[18,10,14,6,4,8,1,1]
data={}
for (key,(name,desc,url,method)),n in zip(S.items(),target):
    rows=load(key+'/results.json')
    assert len(set(r['name'] for r in rows))==n,(name,n)
    assert len(set((r['name'],str(r['scale'])) for r in rows))==len(rows)
    for row in rows:
        assert row['verified'] and row['kind'] in ('adapted','full','scaled')
        row['scale']=str(row['scale'])
        old=load('reference30.json')[key]['rows']
        past=next(a for a in old if a['name']==row['name'] and str(a['scale'])==row['scale'])
        assert all(past[t+'_ms']!=row[t+'_ms'] for t in ('kun','v8','c')),(key,row['name'],'unchanged measurement')
        row['p29_ms']=past['previous_ms']
        row['last_regression']=past['last_regression']
        row['previous_ms']=past['kun_ms']
        row['previous_factor']=past['kun_ms']/row['kun_ms']
        if key=='julia':row['raw']='julia/raw/'+row['name']+'.json'
        if key=='plb2':row['raw']='plb2/raw.jsonl'
        if key=='awfy':row['raw']='awfy/raw/'+row['name']+'.kun.json'
        if key in ['speed','primes']:row['raw']=key+'/raw/'+row['name']+'.json'
        if key=='kostya' and 'raw' not in row:row['raw']='kostya/extra/'+row['name']+'.raw.json'
        row.setdefault('raw',key+'/results.json')
        row.setdefault('rounds',{'awfy':7,'julia':5}.get(key,3))
        assert Path(row['raw']).is_file(),row['raw']
        for t in ['kun','v8','c']:assert math.isfinite(row[t+'_ms']) and row[t+'_ms']>0
    result={k:sum(r['kun_ms']<r[k+'_ms'] for r in rows) for k in ['c','v8']}
    result['adapted']=sum(r['kind']!='full' for r in rows)
    print(key,n,len(rows),result,flush=True)
    data[key]=dict(name=name,desc=desc,url=url,method=method,titles=n,rows=rows,**result)
# Join baseline regression cases by suite, program and input, never by rank.
previous=load('reference30-regressions.json')
def index_control(aw,checks):
    out={('awfy',r['name']):r['speedup'] for r in aw}
    for r in checks:
        name=r['name'].split('/')[-1]
        out[(name,r['scale'])]=r['factor']
    return out
prior={(x['suite'],x['name'],str(x['scale'])):x['paired_speed'] for x in previous}
now=index_control(load('awfy-paired/results.json')['workloads'],load('recheck.json'))
follow=[]
for key,section in data.items():
    for r in section['rows']:
        name=r['name'];size=r['scale']
        if key=='awfy':identity=('awfy',name)
        else:
            if name.startswith('Brainfuck'):name='brainfuck'
            size={'nqueen':'15','recursion_fibonacci':'20','matrix_multiply':'1000','print_to_file':'100000'}.get(name,size)
            identity=(name,size)
        r['previous_watch']=False
        if not r['last_regression']:continue
        assert identity in now,identity
        r['controlled_factor']=now[identity]
        old_pair=prior[(section['name'],r['name'],r['scale'])]
        r['previous_watch']=next(x['previous_watch'] for x in previous if (x['suite'],x['name'],str(x['scale']))==(section['name'],r['name'],r['scale']))
        follow.append(dict(suite=section['name'],name=r['name'],scale=r['scale'],p29_archive_ms=r['p29_ms'],
                   p30_archive_ms=r['previous_ms'],p31_ms=r['kun_ms'],previous_watch=r['previous_watch'],
                   old_pair=old_pair,paired_speed=now[identity]))
dump('regressions.json',follow)
dump('results.json',data)
entries=[r for v in data.values() for r in v['rows']]
def by_title(key):
    return sum(statistics.median([r[key+'_ms']/r['kun_ms'] for r in section['rows'] if r['name']==title])>1
               for section in data.values() for title in {r['name'] for r in section['rows']})
def score(key):
    return dict(wins=sum(r['kun_ms']<r[key+'_ms'] for r in entries),
                wins_5pct=sum(r['kun_ms']<=.95*r[key+'_ms'] for r in entries),
                close=sum(abs(r['kun_ms']/r[key+'_ms']-1)<.05 for r in entries),
                title_wins=by_title(key),
                multi_sample_wins=sum(r['kun_ms']<r[key+'_ms'] and r['rounds']>1 for r in entries))
verdict=dict(inputs=len(entries),titles=sum(v['titles'] for v in data.values()),
             multi_sample=sum(r['rounds']>1 for r in entries),threshold=(3*len(entries))//5+1,
             v8=score('v8'),c=score('c'))
dump('verdict.json',verdict)
with Path('results.csv').open('w',encoding='utf-8-sig',newline='') as h:
    out=csv.writer(h)
    out.writerow(['套件','题目','输入','类型','计时轮数','V31 ms','V8 ms','C ms','V8/V31','C/V31','V31 峰值 KiB','V8 峰值 KiB','C 峰值 KiB','已校验','备注','数据文件','V30 历史 ms','V30/V31 历史比值','0.29.0 归档 ms','是否历史追踪项','V30 / V31 同核对照','历史关注项'])
    for group in data.values():
        for r in group['rows']:
            out.writerow([group['name'],r['name'],r['scale'],r['kind'],r['rounds'],r['kun_ms'],r['v8_ms'],r['c_ms'],r['v8_ms']/r['kun_ms'],r['c_ms']/r['kun_ms'],*[r.get(k+'_kib','') for k in ['kun','v8','c']],'是',r['note'],r['raw'],r['previous_ms'],r['previous_factor'],r['p29_ms'],'是' if r['last_regression'] else '否',r.get('controlled_factor',''),'是' if r['previous_watch'] else '否'])
if Path('layout.html.in').is_file():
    payload=json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
    pairs=load('paired.json')['cases']
    pair_data=[dict(case=n,n=e['n'],**e['median_ms']) for n,e in pairs.items()]
    html=Path('layout.html.in').read_text().replace('@@PAIRS@@',json.dumps(pair_data))
    focused=load('recheck.json')
    awfy=load('awfy-paired/results.json')['workloads']
    detail=[dict(case=x['name'],n=x['scale'],**x['median_ms']) for x in focused]
    detail += [dict(case='AWFY / '+x['name'],n=x['size'],V30=x['p30_ms'],V31=x['p31_ms']) for x in awfy]
    html=html.replace('@@FOLLOW@@',json.dumps(detail))
    html=html.replace('@@HIGHLIGHTS@@',json.dumps([x for x in follow if x['previous_watch']],ensure_ascii=False))
    features=[dict(name=n,key=f['feature'],**f['median_ms']) for n,f in load('features.json').items()]
    html=html.replace('@@FEATURES@@',json.dumps(features))
    for kind in ('all','watch'):
        cases=[x for x in follow if kind=='all' or x['previous_watch']]
        for name,cmp in [('win',lambda x:x>1),('loss',lambda x:x<1)]:
            html=html.replace('@@'+kind+name+'@@',str(sum(cmp(x['paired_speed']) for x in cases)))
    times=load('speed/repeat12.json')['row']
    html=html.replace('@@repeat@@','、'.join(f"{label} {times[tag+'_ms']:.2f}" for tag,label in zip(('kun','v8','c'),('V31','V8','C'))))
    html=html.replace('@@v8pct@@',format(100*verdict['v8']['wins']/len(entries),'.1f'))
    for key,value in verdict['v8'].items():
        html=html.replace('@@v8_'+key+'@@',str(value))
    html=html.replace('@@BUILDS@@',json.dumps({k:v['median_ms'] for k,v in load('../build-times.json')['results'].items()}))
    html=html.replace('@@SAME@@',str(sum(x['identical_to_030'] for x in load('image-proof.json'))))
    html=html.replace('@@SELF@@',json.dumps({k:v['median_ms'] for k,v in load('../native-build-times.json')['results'].items()}))
    html=html.replace('@@NS@@',json.dumps(load('../native-samples.json')))
    Path('report.html').write_text(html.replace('@@PAYLOAD@@',payload))
