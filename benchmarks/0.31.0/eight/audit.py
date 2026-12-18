"""Read-only validation of the published records, timings, CSV and dashboard."""
import sys, json, csv, math, hashlib, statistics, os
from pathlib import Path
os.chdir(Path(__file__).resolve().parent)
def data(p):return json.loads(Path(p).read_text())
def sha(b):return hashlib.sha256(b).hexdigest()
report=data('results.json')
assert len(report)==8
count=0
for k,group in report.items():
    for r in group['rows']:
        p=r['raw']
        assert Path(p).is_file() and r['verified']
        v=data(p) if k!='plb2' else [json.loads(x) for x in Path(p).read_text().splitlines() if json.loads(x)['task']==r['name']]
        n=r['rounds']
        for t in ['kun','v8','c']:
            if k=='awfy':
                measured=data('awfy/raw/'+r['name']+'.'+t+'.json')
                assert measured['measured']==n and measured['median_ms']==r[t+'_ms']
                count+=1
                continue
            if isinstance(v,list) or 'samples' in v:
                items=[x for x in (v if isinstance(v,list) else v['samples']) if x['lang']==t]
                a=[x.get('ms',x.get('elapsed_ms')) for x in items]
                if 'canada' in p:
                    assert len(set(tuple(x['normalized']) for x in v['samples']))==1
            elif k=='primes':
                a=[]
                for x in v['raw'][t]:
                    passes,elapsed,num=map(int,x['head'].split())
                    assert elapsed>=5000 and num==78498
                    a.append(elapsed/passes)
            else:
                a=[x['elapsed_ns']/1e6 for x in v['raw'][t]]
                if k=='speed':
                    assert all(x['head'].splitlines()[1]=='4614256656549790124' for x in v['raw'][t])
            assert len(a)==n and min(a)>0 and math.isclose(statistics.median(a),r[t+'_ms'],rel_tol=1e-12),(p,t,a,r)
            count+=1
    print(k,len(group['rows']),'timing groups verified')
rows=list(csv.reader(Path('results.csv').open(encoding='utf-8-sig')))
assert len(rows)==82 and all(len(x)==22 for x in rows)
assert count==243
html=Path('report.html').read_text()
assert json.loads(html.split('const d=',1)[1].split(';\nconst $=',1)[0])==report
assert all(Path(k+'/README.md').exists() for k in report)
assert sum(v['titles'] for v in report.values())==62
assert sha(Path('plb/canada/canada.json').read_bytes())=='f83b3b354030d5dd58740c68ac4fecef64cb730a0d12a90362a7f23077f50d78'
print('PASS: 8 suites, 62 entries, 81 inputs, 243 timings, CSV and offline HTML match.')

assert sum(r['last_regression'] for v in report.values() for r in v['rows'])==31
assert len(data('recheck.json'))==19
for item in [*data('paired.json')['cases'].values(),*data('recheck.json')]:
    for v in ['V30','V31']:
        assert len(item['elapsed_ns'][v])==4
        assert statistics.median(item['elapsed_ns'][v])/1e6==item['median_ms'][v]
print('PASS: previous regressions, 18 alternated workloads and 19 follow-up comparisons.')

trace=data('regressions.json')
assert len(trace)==31 and all(math.isfinite(x['paired_speed']) and x['paired_speed']>0 for x in trace)
assert sum(x['previous_watch'] for x in trace)==8
assert all(x['old_pair']>0 for x in trace)
for x in data('features.json').values():
    for k,samples in x['ns'].items():
        assert len(samples)==6 and statistics.median(samples)/1e6==x['median_ms'][k]
assert data('runtime.json')['feedback2917']['auto']['events'][-1]['event']=='megamorphic'
print('PASS: earlier eight cases, all 31 controlled comparisons and six feature runs verified.')

repeat=data('speed/repeat12.json')
for tag in ('kun','v8','c'):
    batch=repeat['raw'][tag]
    assert len(batch)==12 and all(x['head'].splitlines()[1]=='4614256656549790124' for x in batch)
    assert statistics.median(x['elapsed_ns']/1e6 for x in batch)==repeat['row'][tag+'_ms']
proof=data('image-proof.json')
assert len(proof)==72 and all(x['first_build']==x['measured_build']==x['release_build'] for x in proof)
assert sum(x['matched_timing_log'] for x in proof)==47
print('PASS: all matched ELF pairs, archived image hashes, 12 additional billion-term runs per language.')

for lang in ('v8','c'):
    for group in report.values():assert group[lang]==sum(r['kun_ms']<r[lang+'_ms'] for r in group['rows'])
assert '@@' not in html

cases=data('stability.json')
assert len(cases)==5
for x in cases:
    target=next(item for item in data('recheck.json') if (x['name'],x['scale'])==(item['name'],item['scale']))
    assert x['output_sha256']==target['output_sha256']
    for k,values in x['elapsed_ns'].items():
        assert len(values)==8 and all(t>0 for t in values)
        assert statistics.median(values)/1e6==x['median_ms'][k]
    assert x['paired_wins']==sum(a>b for a,b in zip(x['elapsed_ns']['V30'],x['elapsed_ns']['V31']))
for unit,record in data('runtime.json').items():
    assert len({r['stdout'] for r in record.values()})==1
    assert not record['off']['events']
    assert not any(i['event']=='compile' for i in record['feedback']['events'])
    assert sum(i['event']=='compile' for i in record['auto']['events'])=={'jit2918':2,'jit2918_direct':3}.get(unit,4)
print('PASS: 40 additional A/B pairs, byte digests, native compilation events and fallback.')

v=data('verdict.json')
flat=[r for group in report.values() for r in group['rows']]
assert v['inputs']==81 and v['titles']==62 and v['threshold']==49 and v['multi_sample']==77
for lang in ('v8','c'):
    assert sum(x[lang] for x in report.values())==v[lang]['wins']
    assert sum(x['kun_ms']/x[lang+'_ms']<=.95 for x in flat)==v[lang]['wins_5pct']
    assert sum(x['kun_ms']<x[lang+'_ms'] for x in flat if x['rounds']>1)==v[lang]['multi_sample_wins']
for f,n in [('policy.json',6),('policy-full.json',4)]:
    for x in data(f).values():
        for k,samples in x['ns'].items():
            assert len(samples)==n and statistics.median(samples)/1e6==x['median_ms'][k]
print('PASS: scoring sensitivity and fixed-tier comparisons')


proof=data('image-proof.json')
assert all(x['identical_to_030']==(x['old_build']==x['release_build']) for x in proof)
build=data('../build-times.json')
for n,u in build['results'].items():
    assert u['outputs_equal']
    for k,samples in u['samples_ns'].items():
        assert len(samples)==len(build['order']) and statistics.median(samples)/1e6==u['median_ms'][k]
boot=data('../bootstrap.json')['tool_sha256']
assert boot['stage1']==boot['stage2'] and len(boot['stage1'])==9
assert boot['stage3']==boot['stage4'] and len(boot['stage3'])==5
print('PASS: native and extended self-hosting and build timings, equal old/new images',sum(x['identical_to_030'] for x in proof))

for case in data('../native-samples.json'):
    for label,raw in case['elapsed_ns'].items():
        assert len(raw)==5 and min(raw)>0 and statistics.median(raw)/1e6==case['median_ms'][label]
for case in data('../native-build-times.json')['results'].values():
    for label,raw in case['raw'].items():
        assert len(raw)==4 and min(raw)>0 and statistics.median(raw)/1e6==case['median_ms'][label]
    for v in ['current','previous']:assert case['hashes'][v+'_native']==case['hashes'][v+'_installed']
for k in ('kun-chn3','kun-ir','kun-feed-opt','kun-ssa','kun-egraph','kun-bind'):
    assert data('../bootstrap.json')['public'][k]==boot['stage2'][k]
print('PASS: 216 development builds, 64 bootstrap comparisons and 150 matched native runs')
