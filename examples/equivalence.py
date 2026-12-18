"""Run a small catalogue of exact equivalence queries in the bundled CLI."""
from pathlib import Path
import subprocess
import json

kun=Path(__file__).resolve().parents[1]/'bin/kun'
cases=[
  ('i < 1254','i <= 1253',[]),
  ('i < 1254','!(1253 < i)',[]),
  ('i < 1254','i <= 1254',[]),
  ('i < len(a)','i <= len(a)-1',[]),
  ('i < n','i != n',[]),
  ('i < n','i != n',['i=0..9','n=10..1000']),
  ('(x+1)-1','x',[]),
  ('(x+1)-1','x',['x=-100..100']),
  ('x*y+z','z+y*x',['x=-100..100','y=-100..100','z=-100..100']),
  ('2*i+2','2*(i+1)',['i=0..11999']),
  ('(x+y)*z','x*z+y*z',['x=-100..100','y=-100..100','z=-100..100']),
  ('x/d*d+x%d','x',['d=1..9223372036854775807']),
  ('x-(x/d)*d','x%d',[]),
  ('x-(x/d)*d','x%d',['d=1..9223372036854775807']),
  ('x != 0 && 9/x > 0','9/x > 0 && x != 0',[]),
  ('x < y || x == y','x <= y',[]),
  ('!(a < b && b < c)','a >= b || b >= c',[]),
  ('x / 2 == 0','x >= -1 && x <= 1',[]),
  ('x / 2 == 0','x >= -1 && x <= 1',['x=-30..30'])
]
for left,right,bounds in cases:
    cmd=[kun,'equiv','--json']
    for b in bounds:
        cmd.extend(['--range',b])
    cmd.extend(['--',left,right])
    result=subprocess.run(cmd,capture_output=True,text=True,timeout=15)
    if result.returncode not in (0,1,2):
        raise RuntimeError(result.stderr)
    item=json.loads(result.stdout)
    if item['status']!=('PROVED','COUNTEREXAMPLE','UNKNOWN')[result.returncode]:
        raise RuntimeError(item)
    print(json.dumps(dict(lhs=left,rhs=right,assumptions=bounds,**item),ensure_ascii=False))
