"""Extended differential matrix. Run separately from the release suite."""
from pathlib import Path
import subprocess as sp
import tempfile, os
forms=['i + 1 <= 5','5 - i > 0','i < 5 && i < 5','1 + i <= 5','i != 5','i + 1 <= 5 && i + 1 <= 5','(i - 1) < 4','i <= 4','i < 5']
bodies=['x = i + 1','x = 1 + i','x = 1 / (5-i)','x = i + 2','x = i * i - i','x = (i + 1) + (i + 1)','x = i + 1; y = x + i']
root=Path(__file__).resolve().parents[1]
e=dict(os.environ,KUN_B29_EXPLAIN='1')
def cmd(*args,inp=b''):
    p=sp.run(args,input=inp,cwd=d,env=e,capture_output=True,timeout=10)
    return p.returncode,p.stdout,p.stderr
count=0
with tempfile.TemporaryDirectory() as t:
 d=Path(t)
 for k,cond in enumerate(forms):
  for j,body in enumerate(bodies):
   src="""fn f(initial: int) {
 let i = initial
 let x = 0
 let y = 0
 while COND {
   BODY
   i = i + 1
 }
 println(x)
 println(i)
 println(y)
}
fn main() {
 let b = int(read())
 if b == 0 { f(9223372036854775807i) }
 if b == 1 { f(-9223372036854775808) }
 if b == 2 { f(3) }
 if b == 3 { f(5) }
}
""".replace('COND',cond).replace('BODY',body)
   (d/'case.kun').write_text(src)
   p=cmd(root/'bin/kun','bytecode','-O','--force','case.kun','v.cvm')
   q=cmd(root/'bin/kun','build','--b29','--opt-stats','--force','case.kun','fast')
   assert p[0]==q[0]==0, (cond,body,p,q)
   for b in [0,2,3]+([1] if k in (1,6) else []):
    vm=cmd(root/'seed/egg-system','v.cvm',inp=bytes([b]))
    fast=cmd(d/'fast',inp=bytes([b]))
    assert vm==fast and vm[0] in (0,70), (cond,body,b,vm,fast)
    count+=1
assert count==203
print("PASS: 203 scalar inputs across 63 generated programs, including both int64 endpoints.")

forms=['i + 1 <= n','n-i>0','i!=n','i<=n-1','i < n+1','i <= n','i + 1 <= len(a)','len(a)-i>0','i<len(a)&&i<len(b)','i+1<=n && i+1<=n']
bodies=['s = s + a[i]', 'let x = a[i];s = s + x; b[i] = s', 'let x = a[i]; if x >= 0 { s=s+1 }']
app="""fn f(i0: int, n: int) {
 let a=array(int,5)
 let b=array(int,3)
 let i=i0
 let s=9
 while COND {
     BODY
     i=i+1
 }
 println(i)
 println(s)
}
fn code(c: int) -> int {
 if c == 0 { return 9223372036854775807i }
 if c == 1 { return -9223372036854775808 }
 return c-3
}
fn main() {
 let i=code(int(read()))
 let n=code(int(read()))
 f(i,n)
}
"""
with tempfile.TemporaryDirectory() as t:
 d=Path(t)
 N=0
 for cond in forms:
  for body in bodies:
   (d/'a.kun').write_text(app.replace('COND',cond).replace('BODY',body))
   rc,_,msg=cmd(root/'bin/kun','bytecode','-O','--force','a.kun','v.cvm')
   assert not rc,msg
   rc,_,msg=cmd(root/'bin/kun','build','--b29','--opt-stats','--force','a.kun','f')
   assert not rc,msg
   for i in (0,1,2,3,4,6,8,9):
    for n in (0,1,2,3,4,6,8,9):
     vm=cmd(root/'seed/egg-system','v.cvm',inp=bytes([i,n]))
     fast=cmd(d/'f',inp=bytes([i,n]))
     assert vm==fast and vm[0] in (0,70), (cond,body,i,n,vm,fast)
     N+=1
 assert N==1920
 print("PASS: 1920 array inputs across 30 generated programs, including ragged lengths.")
