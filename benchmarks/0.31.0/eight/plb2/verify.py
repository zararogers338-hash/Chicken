#!/usr/bin/env python3
"""Independent output checks outside the timed run. No native benchmark dependency."""
import sys, math, bisect, json
from pathlib import Path
BASE=Path(__file__).resolve().parent
def coverage(n):
    """Generate all intervals once; collapse their union and integrate queries."""
    def sample():
        x=11
        while True:
            x=(x+0x9e3779b9)&0xffffffff
            z=((x ^ (x>>16))*0x21f0aaad)&0xffffffff
            z=((z ^ (z>>15))*0x735a2d97)&0xffffffff
            yield z ^ (z>>15)
    rng=sample()
    def intervals():
        for _ in range(n):
            a=next(rng)&((1<<28)-1)
            yield a,a+(next(rng)&16383)
    starts=[];ends=[];prefix=[]
    for a,b in sorted(intervals()):
        if a==b:continue
        if not ends or ends[-1]<a:
            before=(prefix[-1]+ends[-1]-starts[-1]) if ends else 0
            starts.append(a);ends.append(b);prefix.append(before)
        else:
            ends[-1]=max(ends[-1],b)
    def integral(x):
        k=bisect.bisect_right(starts,x)-1
        return 0 if k<0 else prefix[k]+min(x,ends[k])-starts[k]
    return sum(integral(b)-integral(a) for a,b in intervals())
def solve(text):
    """Use direct cell domains and hidden singles, independent of the sparse matrix."""
    grid=list(map(int,text))
    rows=[[9*i+j for j in range(9)] for i in range(9)]
    cols=list(map(list,zip(*rows)))
    boxes=[[9*(r+i)+c+j for i in range(3) for j in range(3)] for r in (0,3,6) for c in (0,3,6)]
    units=rows+cols+boxes
    others=[set.union(*(set(u) for u in units if i in u))-{i} for i in range(81)]
    digits=set(range(1,10))
    def search(board):
        while True:
            avail={i:digits-{board[p] for p in others[i]} for i in range(81) if not board[i]}
            if not avail:
                if all({board[i] for i in u}==digits for u in units): yield board
                return
            choice=min(avail,key=lambda p: len(avail[p]))
            if not avail[choice]:return
            if len(avail[choice])==1:
                board[choice]=next(iter(avail[choice]))
                continue
            done=False
            for unit in units:
                for d in digits-{board[p] for p in unit}:
                    cells=[p for p in unit if p in avail and d in avail[p]]
                    if not cells:return
                    if len(cells)==1:
                        board[cells[0]]=d;done=True;break
                if done:break
            if done:continue
            for d in sorted(avail[choice]):
                branch=board.copy()
                branch[choice]=d
                yield from search(branch)
            return
    hashes=[]
    for result in search(grid):
        h=0
        for v in result:h=(31*h+v)%1000000007
        hashes.append(h)
    assert len(hashes)==1,hashes
    return hashes[0]
def oracle():
    # n=15 count from the n-queens enumeration, OEIS A000170.
    n=1500
    def at(i,j):return (1.0/n/n)*(i-j)*(i+j)
    mid=math.fsum(at(n//2,i)*at(i,n//2) for i in range(n))
    row=[math.fsum(at(i,j) for j in range(n)) for i in range(n)]
    # A is skew-symmetric, so the sum of all entries of A*A is -||A 1||².
    total=-math.fsum(r*r for r in row)
    puzzles=(BASE/'hard20.txt').read_text().splitlines()
    assert len(puzzles)==20 and all(len(p)==81 for p in puzzles)
    solved=[solve(p) for p in puzzles]
    h=0
    for a in solved*200:h=(31*h+a)%1000000007
    return dict(nqueen=[2279184],matmul=[mid,total],sudoku=solved+[h],bedcov=[coverage(1000000)])
if __name__=='__main__':
    print(json.dumps(oracle(),indent=2))
