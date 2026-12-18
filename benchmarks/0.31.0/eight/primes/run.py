import sys,json,statistics
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from trial import execute,save,R
def validate(a):
    for x in a.values():
        p,t,c=map(int,x.split())
        assert p>0 and t>=5000 and c==78498
row=execute("primes","sieve","1,000,000 × 5 s",check=validate,cpu=6,note="单线程，每次重新分配奇数表，表项占 64 位。表中毫秒为每次筛选的摊销耗时。")
raw=json.loads((R/'primes/raw/sieve.json').read_text())['raw']
for k,obs in raw.items():
    rate=[]
    for v in obs:
        p,t,c=map(int,v['head'].split())
        rate.append(p*1000/t)
    row[k+'_passes_s']=statistics.median(rate)
    row[k+'_ms']=1000/statistics.median(rate)
save('primes',[row])
