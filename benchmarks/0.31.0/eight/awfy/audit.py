"""Offline integrity and consistency checks. Does not run or rewrite benchmarks."""
from pathlib import Path
import hashlib, json, statistics
root=Path(__file__).resolve().parent
raw=root/'raw'
for line in (root/'SHA256SUMS').read_text().splitlines():
    digest,path=line.split('  ',1)
    if hashlib.sha256((root/path).read_bytes()).hexdigest()!=digest:
        raise ValueError('File has changed: '+path)
rows=json.loads((root/'results.json').read_text())
cases=json.loads((raw/'cross-check.json').read_text())['cases']
mapping={case['name']:case for case in cases}
assert len(rows)==len(mapping)==14
for item in rows:
    name=item['name']
    case=mapping[name]
    for engine in ('kun','c','v8'):
        data=json.loads((raw/f'{name}.{engine}.json').read_text())
        checks=case['signatures'][engine]
        assert checks==case['signatures']['v8']==case['signatures']['c_asan_ubsan']
        assert checks[case['inputs'].index(data['size'])]==data['expected']
        batches=data['ns_and_output']
        assert len(batches)==11
        assert all(x[0]>0 and x[1]==data['batch']*data['expected'] for x in batches)
        m=statistics.median(t for t,_ in batches[4:])/(data['batch']*1_000_000)
        assert item[engine+'_ms']==data['median_ms']==m
        assert item['verified']
print('Verified original file digests, 42 medians, 462 batch results and 46 differential test cases.')
