import sys,math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from trial import *
def matchfloat(a):
 rows=[list(map(float,t.split())) for t in a.values()]
 assert all(len(row)==len(rows[0]) for row in rows)
 for v in zip(*rows): assert max(v)-min(v)<max(abs(v[0])*1e-7,1e-48),v
if __name__=='__main__':
 for case in sys.argv[1:]:
    if case in ['bench.b','mandel.b']:
        execute('kostya','brainfuck',case,src=R/'kostya'/case,cpu=28 if case=="mandel.b" else 16,id=case,rounds=3,note="直接解释两个上游程序，保留输出长度与 Fletcher-16。")
    if case=='base64':
        execute('kostya','base64','131072 × 8192',cpu=30,rounds=1,params={'N':8192},kind='adapted',note='每轮编码与解码，复用工作区并校验输出，分配方式与原版有别。')
    if case=='fresh':
        execute('kostya','fresh','131072 × 8192',cpu=30,rounds=3,params={'N':8192},kind='adapted',note='每轮分配编码与解码缓冲区，交替完成两步，核对总字节数和内容。')
    if case=='matmul':
        execute('kostya','matmul','1500 × 1500',cpu=16,check=matchfloat,rounds=3,kind='adapted',note='250 分块计算完整矩阵，两个矩阵分别按 1 与 2 缩放。')
