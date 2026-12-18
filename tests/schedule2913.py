"""Exercise the schedule in isolation with dynamic bounds, tile tails and empty axes."""
from pathlib import Path
import subprocess as sp, sys, tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import b29_schedule as S

def var(v): return ('var',v)
def lit(v): return ('lit',v)
def read(a,x): return ('at',a,x)
def plus(x,y): return ('op',62,x,y)
def times(x,y): return ('op',64,x,y)
def loop(s,b,*body):
    return ('loop',('op',67,var(s),b),(*body,('set',s,plus(var(s),lit(1)))))
def start(s,x=lit(0)): return ('set',s,x)
def store(x,y): return ('store',7,x,y)
def acc(x,extra): return store(x,('op',69,read(7,x),extra))
def scale(x): return store(x,('op',71,read(7,x),lit(2)))

i,j,k,r,c,n=(var(v) for v in range(1,7))
idx=plus(times(i,c),j)
term=('op',71,read(8,plus(times(i,n),k)),read(9,plus(times(k,c),j)))
update=acc(idx,term)
inner=loop(3,n,update)
ijd=loop(2,c,scale(idx),start(3),inner,scale(idx))
kji=loop(3,n,start(2),loop(2,c,update))
ijk=loop(1,r,start(2),ijd)
ikj=loop(1,r,start(3),kji)
split=loop(1,r,start(2),loop(2,c,scale(idx)),start(3),kji)
# Pointwise epilogues can be reordered only along independent coordinates.
assert S.match(ijk).interchanged and S.match(ijk).depth==3
assert S.match(ikj).depth==3 and not S.match(ikj).interchanged
assert S.match(split).separate_init
assert S.match(ijd).depth==2 and S.match(kji).depth==2
assert S.match(loop(2,c,start(3),loop(3,n,acc(j,read(9,plus(times(k,c),j))))))
for bad in (
    # The destination needs another column, or addresses overlap.
    loop(2,c,start(3),loop(3,n,acc(idx,read(7,plus(idx,lit(1)))))),
    loop(2,c,start(3),loop(3,n,acc(times(j,lit(0)),read(8,k)))),
    # Bounds or a pointwise initializer carry dependence on the other IV.
    loop(2,c,start(3,j),inner),loop(2,c,start(3),loop(3,j,update)),
    loop(2,c,store(idx,k),start(3),inner),
    loop(2,c,start(3),loop(3,n,update,('set',4,k))),
    loop(2,c,start(3),loop(3,n,('if',c,(update,),()))),
    # Row pitch is too small or dynamic and unproven.
    loop(1,r,start(2),loop(2,lit(5),start(3),loop(3,n,acc(plus(times(i,lit(4)),j),term)))),
    loop(1,r,start(2),loop(2,c,start(3),loop(3,n,acc(plus(times(i,r),j),term)))),
    loop(1,r,start(2),loop(2,c,start(3),loop(3,i,update)))
):
    assert S.match(bad) is None, bad

def expr(e):
    kind,a,*rest=e
    if kind=='lit':return str(a)
    if kind=='var':return 'v'+str(a)
    if kind=='at':return f'a{a}[{expr(rest[0])}]'
    assert kind=='op'
    op={62:'+',64:'*',67:'<',69:'+',71:'*'}[a]
    return '('+expr(rest[0])+op+expr(rest[1])+')'

def plain(tree):
    kind=tree[0]
    if kind=='loop':
        return 'while('+expr(tree[1])+'){\n'+'\n'.join(plain(v) for v in tree[2])+'\n}'
    if kind=='set':return f'v{tree[1]}={expr(tree[2])};'
    if kind=='store':return f'a{tree[1]}[{expr(tree[2])}]={expr(tree[3])};'
    raise ValueError(tree)

def emit_pair(number,tree):
    signature='(long long *s,double *restrict a7,const double *restrict a8,const double *restrict a9)'
    opening=''.join(f'long long v{i}=s[{i}];' for i in range(1,7))
    ending=''.join(f's[{i}]=v{i};' for i in range(1,7))
    plan=S.match(tree)
    optimized='\n'.join(S.emit(plan,expr,plain,'#pragma GCC ivdep'))
    return (
        f'static void plain{number}{signature}{{{opening}\n{plain(tree)}\n{ending}}}\n'
        f'static void tiled{number}{signature}{{{opening}\n{optimized}\n{ending}}}\n'
    )

trees=(ijk,ikj,split,ijd,kji,loop(2,c,start(3,lit(2)),inner))
code=r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
static double x[10000], y[10000], left[10000], right[10000];
typedef void (*kernel)(long long *,double *,const double *,const double *);
''' + ''.join(emit_pair(z,tr) for z,tr in enumerate(trees)) + r'''
static kernel ref[] = {plain0,plain1,plain2,plain3,plain4,plain5};
static kernel fast[] = {tiled0,tiled1,tiled2,tiled3,tiled4,tiled5};

int main(void){
  for (int p=0;p<10000;p++){
    left[p]=((p*1127)%113-56)/11.0;
    right[p]=((p*913)%169-84)/13.0;
  }
  const int I[]={0,1,7,8,9,17}, J[]={0,1,63,64,65,130}, K[]={0,1,31,32,33,67};
  int count=0;
  for (int q=0;q<6;q++) for(int u=0;u<6;u++) for(int v=0;v<6;v++) for(int w=0;w<6;w++){
    long long a[]={0,q<3?1:0,3,5,I[u],J[v],K[w]}, b[7];
    memcpy(b,a,sizeof a);
    for(int p=0;p<10000;p++)x[p]=y[p]=((p*1947)%427-213)/37.0;
    ref[q](a,x,left,right);
    fast[q](b,y,left,right);
    assert(!memcmp(x,y,sizeof x));
    assert(!memcmp(a,b,sizeof a));
    ++count;
  }
  printf("PASS: %d dynamic reduction schedules, all output bits and live-out counters including empty and tail blocks.\n",count);
}
'''
with tempfile.TemporaryDirectory() as td:
    folder=Path(td)
    src=folder/'out.c'
    src.write_text(code)
    exe=folder/'check'
    sp.run(['cc','-std=c11','-O3','-ffp-contract=off','-fno-fast-math',src,'-o',exe],check=True,timeout=60)
    sp.run([exe],check=True,timeout=30)
