#!/usr/bin/env python3
"""Cross-check timing summaries and outputs without re-running a timed binary."""
from collections import OrderedDict
from pathlib import Path
import hashlib,json,statistics,sys,math,os
os.chdir(Path(__file__).resolve().parent)
sys.set_int_max_str_digits(0)

def primes(n):
    bits=bytearray(b'\1')*n
    bits[:2]=b'\0\0'
    for i in range(2,math.isqrt(n)+1):
        if bits[i]:
            bits[i*i::i]=bytes((n-1-i*i)//i+1)
    return bits

def oracle(name,args):
    if name=='helloworld':return f"Hello world {args[0]}!\n"
    n=int(args[0])
    if name=='coro-prime-sieve':
        return ''.join(f"{i}\n" for i in [i for i,b in enumerate(primes(50000)) if b][:n])
    if name=='nsieve':
        return ''.join(f"{k} {primes(k).count(1)}\n" for k in [10000<<(n-i) for i in range(3)])
    if name=='http-server':return f'{n*(n+1)//2}\n'
    if name=='json-serde':
        val=json.loads(Path('sample.json').read_text())
        s=json.dumps(val,separators=(',',':'))
        return s+'\n['+','.join([s]*n)+']\n'
    if name=='edigits':
        def series(a,b):
            if a+1==b:return 1,a
            mid=(a+b)//2
            u,v=series(a,mid)
            w,z=series(mid,b)
            return u*z+w,v*z
        a,b=series(1,n//3+801)
        return str((b+a)*10**(n-1)//b)+'\n'
    if name=='lru':
        entries=OrderedDict()
        a,b,hits,count=0,1,0,int(args[1])
        for _ in range(count):
            a=(1103515245*a+12345)%2147483648
            b=(1103515245*b+12345)%2147483648
            x,y=a%(n*10),b%(n*10)
            entries[x]=x
            entries.move_to_end(x)
            if len(entries)>n:entries.popitem(last=False)
            if y in entries:
                hits+=1
                entries.move_to_end(y)
        return f"{hits}\n{count-hits}\n"
    if name=='merkletrees':
        return f"{2**(n+1)}\ntrue\n"+''.join(f"{2**(n-i+4)} {2**(n+4)}\n" for i in range(4,n+1,2))+f"{2**n}\ntrue\n"
    if name=='secp256k1':
        # Independent verification by OpenSSL already in the three-way comparison.
        return None
    raise KeyError(name)

def check():
    summary=json.loads(Path('standalone.json').read_text())
    spec=json.loads(Path('cases.json').read_text())
    assert len(spec)==len(summary)
    for r,(name,scale,kind,note) in zip(summary,spec):
        assert (r['name'],r['scale'],r['kind'],r['note'])==(name,scale,kind,note) and r['verified']
        args=scale.split()
        rows=json.loads((Path('raw')/(name+'-'+'-'.join(args)+'.json')).read_text())
        assert len(rows)%3==0 and len(rows)>0
        assert len(set(s['sha256'] for s in rows))==1
        assert all(s['returncode']==0 and s['bytes']>0 and not s['stderr'] for s in rows)
        for l in ['kun','v8','c']:
            trials=[s for s in rows if s['lang']==l]
            assert [s['round'] for s in trials]==list(range(1,len(rows)//3+1))
            assert statistics.median(s['ms'] for s in trials)==r[l+'_ms']
        want=oracle(name,args)
        if want is not None:assert hashlib.sha256(want.encode()).hexdigest()==rows[0]['sha256']
        print(name,scale,'OK',len(rows),rows[0]['sha256'],'Python oracle' if want else 'OpenSSL vs Kun and V8',flush=True)
if __name__=='__main__':check()
