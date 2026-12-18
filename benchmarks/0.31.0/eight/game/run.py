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
        opts=dict(name=name,params={'N':n},scale=n,rounds=1 if (name,n) in {('binarytrees',21),('fannkuch-redux',11),('fannkuch-redux',12),('mandelbrot',16000)} else 3,cpu=cpu,id=name+'-'+str(n))
        if name in ('nbody','spectral-norm'):opts.update(check=validate_float)
        if name=='nbody':opts.update(kind='adapted',note='以相邻步距离为初值做四轮牛顿迭代求平方根，核对两次能量。')
        if name=='binarytrees':opts.update(kind='adapted',note='完整节点计数。超过 11 层分批构造子树，仅保留一棵深度 11 子树跨越主循环。')
        if name=='pidigits':opts.update(note='逐位流式大数算法，输出裸数字并逐位核对。')
        if name=='fannkuch-redux':opts.update(note='遍历所有排列，核对校验和、最大翻转数和排列数。')
        execute('game',**opts)
