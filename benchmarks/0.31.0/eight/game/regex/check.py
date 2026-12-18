#!/usr/bin/env python3
"""Independent whole-input oracle, boundary proof by exhaustion, trial-log checker."""
import hashlib, itertools, json, os, re, statistics, sys
from pathlib import Path

BASE=Path(__file__).resolve().parent
patterns=[
  "agggtaaa|tttaccct",
  "[cgt]gggtaaa|tttaccc[acg]",
  "a[act]ggtaaa|tttacc[agt]t",
  "ag[act]gtaaa|tttac[agt]ct",
  "agg[act]taaa|ttta[agt]cct",
  "aggg[acg]aaa|ttt[cgt]ccct",
  "agggt[cgt]aa|tt[acg]accct",
  "agggta[cgt]a|t[acg]taccct",
  "agggtaa[cgt]|[acg]ttaccct"
]
changes=[
    ('tHa[Nt]','<4>'),
    ('aND|caN|Ha[DS]|WaS','<3>'),
    ('a[NSt]|BY','<2>'),
    ('<[^>]*>','|'),
    (r'\|[^|][^|]*\|','-'),
]

def boundary_check():
    # Enumerate all concrete lowercase motif sequences and short substitutions.
    for pattern in patterns+[p for p,_ in changes[:3]]:
        for branch in pattern.split('|'):
            classes=re.findall(r'\[([^\]]+)\]|(.)',branch)
            for cs in itertools.product(*(a or b for a,b in classes)):
                word=''.join(cs)
                assert re.fullmatch(branch,word)
                assert 'A' not in word
                if pattern not in patterns:assert 'g' not in word
                for i in range(1,len(word)):
                    # Word crosses the chosen 'cg|a' cut if all overlapping bytes agree.
                    assert word[max(0,i-2):i+1] != 'cga'[max(0,2-i):],(pattern,word,i)
    print('A and cg|a boundaries checked',flush=True)

def oracle(n):
    source=(Path(os.environ['DNA'])/f'{n}.fa').read_bytes()
    s=re.sub(rb'>.*\n|\n',b'',source)
    assert len(s)==10*n and b'|' not in s and b'-' not in s
    cleaned=len(s)
    answer=''
    for p in patterns:
        answer+=f'{p} {len(re.findall(p.encode(),s))}\n'
    for p,r in changes:s=re.sub(p.encode(),r.encode(),s)
    answer+=f'\n{len(source)}\n{cleaned}\n{len(s)}\n'
    return {'n':n,'sha256':hashlib.sha256(source).hexdigest(),'stdout':answer}

def check_trials(result):
    n=int(result['scale'])
    ref=json.loads((BASE/'raw'/f'{n}.oracle.json').read_text())
    trials=json.loads((BASE/'raw'/f'{n}.json').read_text())
    assert len(trials)>0 and len(trials)%3==0
    for row in trials:
        assert row['rc']==0 and row['stderr']==''
        assert row['input_sha256']==ref['sha256'] and row['stdout']==ref['stdout']
    for lang in ('kun','v8','c'):
        times=[r['ms'] for r in trials if r['lang']==lang]
        assert len(times)==len(trials)//3 and statistics.median(times)==result[lang+'_ms']
    print(n,len(trials),'trials checked',ref['sha256'],flush=True)

if __name__=='__main__':
    boundary_check()
    if '--oracle' in sys.argv:
        for n in (250000,2500000,5000000):
            reference=oracle(n)
            (BASE/'raw'/f'{n}.oracle.json').write_text(json.dumps(reference,indent=2)+'\n')
            print(n,reference['stdout'].strip().splitlines()[-3:],flush=True)
    else:
        results=json.loads((BASE/'results.json').read_text())
        for r in results:check_trials(r)
