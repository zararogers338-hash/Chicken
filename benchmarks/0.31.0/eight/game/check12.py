import sys,math,json,argparse
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from trial import *
def validate_float(a):
    lines=[list(map(float,x.split())) for x in a.values()]
    assert all(len(y)==len(lines[0]) for y in lines)
    for row in zip(*lines):assert max(row)-min(row)<5e-9,row
if __name__=='__main__':
    name=sys.argv[1]
    cpu=int(sys.argv[2])
    for n in map(int,sys.argv[3:]):
        opts=dict(name=name,params={'N':n},scale=n,rounds=1,cpu=cpu,id=name+'-repeat-'+str(n))
        if name in ('nbody','spectral-norm'):opts.update(check=validate_float)
        if name=='nbody':opts.update(kind='adapted',note='以相邻步距离为初值做四轮牛顿迭代求平方根，核对两次能量。')
        execute('game',**opts)
