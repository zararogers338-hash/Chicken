#!/usr/bin/env python3
"""Independent aggregate checks for all 120 timed records; uses the standard library."""
import json, math, statistics, hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parent
def integers(seed=11):
    while True:
        seed=(1664525*seed+1013904223)&0xffffffff
        yield seed
def matrix():
    # Complete matrix column sums and row sums avoid reproducing the timed triple loop.
    ca=[0.0]*1000
    rb=[0.0]*1000
    ar=[0.0]*1000
    bc=[0.0]*1000
    for r in range(0,1000,250):
        for c in range(0,1000,250):
            g=integers(11+r*1000+c)
            h=integers(11+1000000+r*1000+c)
            for i in range(r,r+250):
                for j in range(c,c+250):
                    a=next(g)/2**32
                    b=next(h)/2**32
                    ca[j]+=a
                    rb[i]+=b
                    if i==500:ar[j]=a
                    if j==500:bc[i]=b
    return [math.fsum(a*b for a,b in zip(ar,bc)),math.fsum(a*b for a,b in zip(ca,rb))]
def gram(rows):
    return [[sum(x*y for x,y in zip(u,v)) for v in rows] for u in rows]
def moment(rows):
    # tr((X'X)^4) = ||(XX')^2||_F^2
    return math.fsum(val**2 for row in gram(gram(rows)) for val in row)
def moments():
    stream=integers()
    def gaussian():
        while True:
            u=next(stream)/2**31-1
            v=next(stream)/2**31-1
            r=u*u+v*v
            if 0<r<1:return u*math.sqrt(-2*math.log(r)/r)
    first=[];second=[]
    for _ in range(1000):
        a,b,c,d=[[[gaussian() for _ in range(5)] for _ in range(5)] for _ in range(4)]
        p=[i+j+k+l for i,j,k,l in zip(a,b,c,d)]
        m=[i+j for i,j in zip(a+c,b+d)]
        first.append(moment(p));second.append(moment(m))
    return [statistics.stdev(h)/statistics.mean(h) for h in (first,second)]
def mandel(c):
    z=c
    for t in range(80):
        if z.real*z.real+z.imag*z.imag>4:return t
        z=z*z+c
    return 80
def oracle():
    gen=integers()
    sortedtotal=0.
    for _ in range(100):
        batch=sorted(next(gen)/2**32 for _ in range(5000))
        for rank,value in enumerate(batch,1):sortedtotal+=rank*value
    gen=integers()
    pi=math.fsum(1/(k*k) for k in range(1,10001))
    f,g=0,1
    for _ in range(20):f,g=g,f+g
    printed=b''.join(f'{k} {k+1}\n'.encode() for k in range(1,100001))
    grid=sum(mandel(complex(-2+i*.1,-1+j*.1)) for i in range(26) for j in range(21))
    return dict(recursion_fibonacci=[f*1000],parse_integers=[sum(next(gen) for _ in range(100000))],
                print_to_file=dict(bytes=len(printed),sha256=hashlib.sha256(printed).hexdigest()),
                userfunc_mandelbrot=[1000*grid],recursion_quicksort=[0,sortedtotal],
                iteration_pi_sum=[pi,pi*500],matrix_statistics=moments(),matrix_multiply=matrix())
if __name__=='__main__':
    expected=oracle()
    for name,want in expected.items():
        records=json.loads((ROOT/'raw'/(name+'.json')).read_text())['samples']
        assert len(records)==15
        for rec in records:
            got=rec['answer']
            if name in ['matrix_multiply','matrix_statistics','iteration_pi_sum','recursion_quicksort']:
                assert len(want)==len(got) and all(math.isclose(x,y,rel_tol=1e-12,abs_tol=1e-12) for x,y in zip(want,got)),(name,want,got)
            else:assert got==want,(name,want,got)
    (ROOT/'oracle.json').write_text(json.dumps(expected,indent=2)+'\n')
    print('All 120 process results matched independent checks.')
