"""Offline check of all timing samples, request order and medians."""
from pathlib import Path
import hashlib, json, statistics
folder=Path(__file__).resolve().parent
for entry in (folder/'SHA256SUMS').read_text().splitlines():
    digest,name=entry.split('  ',1)
    assert hashlib.sha256((folder/name).read_bytes()).hexdigest()==digest,name
raw=json.loads((folder/'raw.json').read_text())
out=json.loads((folder/'results.json').read_text())
assert hashlib.sha256((folder/'compiler-measured.sha256').read_bytes()).hexdigest()==raw['versions']['31']['sha256']
assert len(raw['workloads'])==len(out['workloads'])==14
assert raw['warmup_per_version']==4 and raw['pairs_per_task']==14
for index,(task,row) in enumerate(zip(raw['workloads'],out['workloads'])):
    assert task['name']==row['name']
    assert task['binaries']['30']==task['binaries']['31']
    assert len(task['samples'])==18
    expected=task['batch']*task['signature']
    for i,pair in enumerate(task['samples']):
        assert pair['warmup']==(i<4)
        assert pair['order']==(['31','30'] if (index+i)%2 else ['30','31'])
        for v in ('30','31'):
            elapsed,checksum=pair[v]
            assert elapsed>0 and checksum==expected
    pairs=task['samples'][4:]
    for v in ('30','31'):
        assert statistics.median(s[v][0] for s in pairs)/task['batch']/1e6==row['p'+v+'_ms']
    ratios=[s['30'][0]/s['31'][0] for s in pairs]
    assert statistics.median(ratios)==row['paired_median']
    assert sum(r>1 for r in ratios)==row['wins']
    assert row['p30_ms']/row['p31_ms']==row['speedup']
assert out['faster']==sum(t['speedup']>1 for t in out['workloads'])
assert statistics.geometric_mean(t['speedup'] for t in out['workloads'])==out['geometric_mean']
assert statistics.geometric_mean(t['paired_median'] for t in out['workloads'])==out['paired_geometric_mean']
print('Verified all 504 batches including 196 measured pairs across 14 tasks.')
