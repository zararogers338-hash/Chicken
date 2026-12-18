"""Differential sample of 25,000 local integer IR trees, seed 295. Run from release root."""
import sys,random
from pathlib import Path
sys.path.insert(0,str(Path('tools').resolve()))
import b29_ssa as s
r=random.Random(295)
def evalx(actions,initial):
  names=initial.copy()
  stk=[]
  for k,a in actions[4:-4]:
    if k=='imm':stk.append(a)
    if k=='dup':stk.append(stk[-1])
    if k=='read':stk.append(names[a])
    if k=='write':names[a]=stk.pop()
    if k=='math':
     y=stk.pop()
     x=stk.pop()
     if a>61:
      x=x-(1<<64) if x>=1<<63 else x
      y=y-(1<<64) if y>=1<<63 else y
     if a in (24,25,65,66):
      if not y:return (a,'zero')
      if x==-(1<<63) and y==-1:return (a,'overflow')
      q=abs(x)//abs(y)*(-1 if x*y<0 else 1)
      z=q if a in (24,65) else x-q*y
     else:z={21:x+y,22:x-y,23:x*y,26:int(x==y),27:int(x<y),61:x^y,62:x+y,63:x-y,64:x*y,67:int(x<y)}[a]
     if a>61 and not -(1<<63)<=z<1<<63:return (a,'overflow')
     stk.append(z & ((1<<64)-1))
  return names
words=[0,1,2,7,29,45,123,1<<63,(1<<63)-1,(1<<64)-1,(1<<64)-2]
def expr(n):
 if n and r.randrange(3)!=0:return expr(n-1)+expr(n-1)+[('math',r.choice([21,22,23,24,25,26,27,61,62,63,64,65,66,67]))]
 return [r.choice([('read',r.choice([1,2,3,4])),('imm',r.choice(words))])]
head=[("read",1),("imm",9),("math",67),("exit",0)]
step=[("read",1),("imm",1),("math",62),("write",1)]
count=0
for j in range(25000):
 actions=list(head)
 for k in range(r.choice([1,2,3,4])):
  actions+=expr(3)+[('write',r.choice([2,3,4]))]
 actions+=step
 plan=s.candidate(actions)
 if not plan:continue
 for i in [0,4,8]:
  start={1:i,2:r.choice(words),3:r.choice(words),4:r.choice(words)}
  a=evalx(actions,start)
  b=evalx(plan,start)
  assert a==b,(actions,plan,start,a,b)
  count+=1
assert count > 1000
print('PASS:',count,'typed or numbered SSA body evaluations against original actions')
