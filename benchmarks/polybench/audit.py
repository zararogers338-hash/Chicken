#!/usr/bin/env python3
"""Replay-independent verification and reporting for the four PolyBench/C runs."""
import argparse
import collections
import csv
import hashlib
import io
import itertools
import json
import math
from pathlib import Path
import statistics

ROOT=Path(__file__).resolve().parent
TAGS=('b30','b31','v8','gcc')
OTHERS=('b30','v8','gcc')
SETS={'small':('small',12,12), 'medium':('medium',12,6),
      'repeat-small':('small',20,16), 'repeat-medium':('medium',20,16)}
MANIFESTS={
    'b30':'237aa1dc1a6b8c92614ea374e10a3a8e5db0c3005a74e5c6cc7923d622f504f1',
    'b31':'65d88f68710c8746a892867d0f80f4ff713a013f0baf32f30912c530854bafa8',
}
INPUT_SHA='de00386f43239dbfb796a8f2bd441df86fde6394f89a743bff4269ee9dc0f455'

def check(test,msg):
    if not test: raise ValueError(msg)

def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()

def verify_order(order,rounds,what):
    check(len(order)==rounds and all(sorted(r)==sorted(TAGS) for r in order),what+' order')
    for col in zip(*order):
        check(collections.Counter(col)=={v:rounds//4 for v in TAGS},what+' positions')
    for a,b in itertools.combinations(TAGS,2):
        check(sum(r.index(a)<r.index(b) for r in order)==rounds//2,what+' pair order')

def audit_case(c,name,rounds,warmups,batch):
    check(c['verified'] and c['batch']==batch,name+' not verified')
    verify_order(c['order'],rounds,name)
    check(len(c['warmup_order'])==warmups and
          all(sorted(r)==sorted(TAGS) for r in c['warmup_order']),name+' warmup order')
    for t in TAGS:
        ns=c['raw_batch_ns'][t]
        wu=c['warmup_batch_ns'][t]
        check(len(ns)==rounds and len(wu)==warmups and all(type(x)==int and x>0 for x in ns+wu),
              name+' invalid timings')
        ms=[x/(1e6*batch) for x in ns]
        check(ms==c['workload_ms'][t],name+' invalid units')
        check(statistics.median(ms)==c['medians_ms'][t],name+' median')
        check(sorted(ms)[math.ceil(.95*rounds)-1]==c['p95_ms'][t],name+' P95')
        if t!='b31':
            wins=sum(x<y for x,y in zip(c['raw_batch_ns']['b31'],ns))
            check(c['b31_faster_rounds'][t]==wins,name+' wins')

def compare(rows):
    stats={}
    for t in OTHERS:
        ratios=[r[t+'_over_b31'] for r in rows]
        stats[t]=dict(faster=sum(v>1 for v in ratios),slower=sum(v<1 for v in ratios),
                      ties=sum(v==1 for v in ratios),geomean=statistics.geometric_mean(ratios))
    return dict(count=len(rows),same_kun_images=sum(r['same_kun_sha256'] for r in rows),
                near_overhead=sum(bool(r['overhead_10pct']) for r in rows),ratios=stats)

def to_csv(rows):
    f=io.StringIO(newline='')
    w=csv.DictWriter(f,fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
    return f.getvalue().encode('utf-8')

def evaluate(suite):
    check(sha(suite/'inputs.json')==INPUT_SHA,'input manifest')
    inputs=json.loads((suite/'inputs.json').read_bytes())
    for rel,digest in inputs['sources'].items():
        check(sha(suite/rel)==digest,'source '+rel)
    upstream=(suite/'upstream.sha256').read_text().splitlines()
    for line in upstream:
        digest,rel=line.split('  ',1)
        check(sha(suite/'upstream'/rel)==digest,'upstream '+rel)
    groups={}
    by_name={}
    versions={}
    empty={}
    for title,(size,rounds,warmups) in SETS.items():
        report=json.loads((ROOT/(title+'.json')).read_bytes())
        check(report['verified'] and report['complete'] and report['dataset']==size.upper(),title+' dataset')
        check(report['rounds']==rounds and report['warmups']==warmups,title+' trials')
        check(report['cpu']==6 and not report['b31_compile_env'],title+' settings')
        check(sha(ROOT/'run.py')==report['driver_sha256'],title+' driver')
        for src,digest in report['sources'].items():
            check(sha(suite/src)==digest,title+' reference dependency')
        for tag,expected in MANIFESTS.items():
            check(report['compiler_manifests'][tag]['sha256']==expected,title+' compiler')
        if versions: check(report['versions']==versions,title+' versions')
        versions=report['versions']
        check(set(report['cases'])==set(inputs[size]),title+' missing kernels')
        audit_case(report['empty'],'empty',120,30,1)
        empty[title]=report['empty']['medians_ms']
        rows=[]
        for name,c in report['cases'].items():
            locked=inputs[size][name]
            audit_case(c,name,rounds,warmups,locked['batch'])
            check(report['medians_ms'][name]==c['medians_ms'],name+' top-level medians')
            for key in ('oracle_sha256','expected','size','kun_sha256','js_sha256','generated_c_sha256'):
                if key in locked:check(c[key]==locked[key],name+' lock: '+key)
            check(len(c['expected'])==2*len(c['size']) and min(c['size'])>0,name+' extents')
            check(math.isfinite(c['minimum']) and math.isfinite(c['maximum']) and c['maximum']>c['minimum'],name+' range')
            for tag in ('b30','b31'):
                check('B-29 CHN3:' in c['compile_log'][tag],name+' native log')
            identity=(c['expected'],c['oracle_sha256'],c['kun_sha256'],c['js_sha256'],
                      c['generated_c_sha256'],c['native_sha256'])
            index=size,name
            if index in by_name:check(by_name[index]==identity,name+' repeat images')
            by_name[index]=identity
            med=c['medians_ms']
            row=dict(dataset=size.upper(),kernel=name,group=c['group'],dimensions=c['params'],
                     shape=c['shape'],datatype=c['datatype'],rounds=rounds,warmups=warmups,
                     batch=c['batch'],output_elements=sum(c['size']))
            row.update({t+'_ms':med[t] for t in TAGS})
            row.update({t+'_p95_ms':c['p95_ms'][t] for t in TAGS})
            row.update({t+'_over_b31':med[t]/med['b31'] for t in OTHERS})
            row.update({'b31_beats_'+t+'_rounds':c['b31_faster_rounds'][t] for t in OTHERS})
            row['same_kun_sha256']=c['native_sha256']['b30']==c['native_sha256']['b31']
            row['overhead_10pct']=' '.join(t for t in TAGS if empty[title][t]*10>=c['batch']*med[t])
            row['oracle_sha256']=c['oracle_sha256']
            row['verified']=True
            rows.append(row)
        groups[title]=rows
    primary=groups['small']+groups['medium']
    repeat=groups['repeat-small']+groups['repeat-medium']
    check(len(primary)==len(repeat)==34,'expect 34 workload sizes')
    stats={k:compare(v) for k,v in groups.items()}
    stats.update(primary=compare(primary),repeat=compare(repeat))
    confirmed={}
    for t in OTHERS:
        both=sum(a[t+'_over_b31']>1 and b[t+'_over_b31']>1 for a,b in zip(primary,repeat))
        either=sum(a[t+'_over_b31']>1 or b[t+'_over_b31']>1 for a,b in zip(primary,repeat))
        confirmed[t]=dict(faster_in_both=both,ranking_changed=either-both)
    timed=sum(4*n*len(groups[k]) for k,(_,n,w) in SETS.items())
    warm=sum(4*w*len(groups[k]) for k,(_,n,w) in SETS.items())
    result=dict(versions=versions,cpu=6,upstream_files=len(upstream),source_locks=len(inputs['sources']),
                verified=True,timed_batches=timed,warmup_batches=warm,empty_batches=4*150*4,
                groups=stats,confirmation=confirmed,empty_medians_ms=empty)
    return {'results.csv':to_csv(primary),'repeat.csv':to_csv(repeat),
            'summary.json':(json.dumps(result,indent=2,ensure_ascii=False)+'\n').encode('utf8')}

if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('--suite',type=Path,default=ROOT.parent/'preview13')
    cli.add_argument('--generate',action='store_true',help='write the two CSV tables and summary.json')
    opts=cli.parse_args()
    outputs=evaluate(opts.suite)
    for name,value in outputs.items():
        if opts.generate:(ROOT/name).write_bytes(value)
        check((ROOT/name).read_bytes()==value,'summary mismatch: '+name)
    print('PASS: 34 input sizes, 4 engines, 2 independent runs')
    print('PASS: source locks, C oracle digests, executable identity, balanced order, medians, P95 and win counts')
    print('PASS: results.csv, repeat.csv, summary.json')
