"""Differential testing for the small Kun e-graph. No Python eval."""
from pathlib import Path
import ast, itertools, random, subprocess as sp, tempfile, json, os, hashlib
here=Path(__file__).resolve().parent
root=here.parents[1]
kun=root/'bin/kun'
rnd=random.Random(29181218)
lo=-(1<<63);hi=(1<<63)-1
def check(tree,env):
    if isinstance(tree,ast.Name):return env[tree.id]
    if isinstance(tree,ast.Constant):return tree.value
    assert isinstance(tree,ast.BinOp)
    a=check(tree.left,env);b=check(tree.right,env)
    if isinstance(tree.op,ast.Mult):v=a*b
    elif isinstance(tree.op,ast.Sub):v=a-b
    elif isinstance(tree.op,ast.Add):v=a+b
    else:raise ValueError()
    if not lo<=v<=hi:raise OverflowError()
    return v
def outcome(tree,env):
    try:return check(tree,env)
    except OverflowError:return 'OVERFLOW'
def expr(n):
    if not n:return rnd.choice(['x','y','0','1','2','17','4294967295'])
    a=expr(n-1);b=expr(max(0,n-2))
    return rnd.choice(['('+a+'+'+b+')','('+a+'-'+b+')','('+a+'*'+b+')','('+a+'+0)','('+a+'*1)','(0*'+a+')','('+a+'-'+a+')'])
def launch(cmd,data,status=0):
    r=sp.run(cmd,cwd=work,input=data,capture_output=True,timeout=135)
    assert r.returncode==status,(r.returncode,r.stderr[:300],r.stdout[:160])
    return r.stdout
with tempfile.TemporaryDirectory() as td:
    work=Path(td)
    src=here/'closure.kun'
    launch([kun,'build','--b29','--force',src,work/'opt'],b'')
    launch([kun,'bytecode','--force',src,'unit.cvm'],b'')
    cases=[];used=set()
    while len(cases)<1200:
        source=expr(rnd.randint(2,5))
        if source in used:continue
        used.add(source)
        choice=len(cases)%5
        if choice==0:case=source+' = ('+source+')*1+0'
        elif choice==1:case='('+source+')+x = x+('+source+')'
        elif choice==2:case=source+' = '+expr(3)
        else:case=source
        if len(case)>480 or sum(isinstance(n,(ast.Constant,ast.BinOp,ast.Name)) for t in case.split('=') for n in ast.walk(ast.parse(t.strip(),mode='eval')))>120:continue
        cases.append(case)
    cases+=['(x+1)*0 = 0','(x*x)-(x*x) = 0','(x*0)+(y*1) = y','x+x = 2*x','value*(1+0) = value','amount-0 = amount','x-y = y-x','(x+1)-1 = x','(x+1)*0']
    data=('\n'.join(cases)+'\n').encode()
    fast=launch([work/'opt'],data)
    vm=launch([root/'seed/egg-system','unit.cvm'],data)
    assert fast==vm
    rows=fast.decode().splitlines()
    assert len(rows)==len(cases)
    for i,answer in enumerate(['UNKNOWN','UNKNOWN','PROVED','PROVED','PROVED','PROVED','UNKNOWN','UNKNOWN']):
        assert rows[1200+i].startswith(answer+' '),rows[1200+i]
    vectors=[dict(x=a,y=b,amount=a,value=b) for a,b in itertools.product([lo,lo+1,-2,-1,0,1,2,3037000500,hi-1,hi],repeat=2)]
    success=unknown=overflow=smaller=0
    for i,(case,row) in enumerate(zip(cases,rows)):
        left,*right=[q.strip() for q in case.split('=')]
        if right:
            state,row=row.split(' ',1)
            assert state in ('PROVED','UNKNOWN')
            if i<1200 and i%5<2:assert state=='PROVED',case
            if state=='PROVED':success+=1
            else:unknown+=1
        trees=[ast.parse(q,mode='eval').body for q in (left,row,*right)]
        smaller+=sum(isinstance(n,ast.BinOp) for n in ast.walk(trees[1]))<sum(isinstance(n,ast.BinOp) for n in ast.walk(trees[0]))
        for env in vectors:
            v=outcome(trees[0],env);overflow+=v=='OVERFLOW'
            assert outcome(trees[1],env)==v,(case,row,env)
            if right and state=='PROVED':assert outcome(trees[2],env)==v,(case,row,env)
    # Independently ask the existing compiler to prove bounded reductions.
    compared=0
    for source in ['x*1+0','(x+0)*1','(x*1)+(0*x)','(x*2)+0','(x*1)-(0*x)','x+x','(x+x)*1','(x+x)*0','x-0','(x+0)*(1+0)']:
        out=launch([work/'opt'],(source+'\n').encode()).decode().strip()
        proof=json.loads(launch([kun,'equiv',source,out,'--range','x=-128..128','--json'],b''))
        assert proof['status']=='PROVED',proof
        reduced=json.loads(launch([kun,'egraph',source,'--range','x=-128..128','--json'],b''))
        for x in range(-128,129):
            assert outcome(ast.parse(out,mode='eval').body,{'x':x})==outcome(ast.parse(reduced['result'],mode='eval').body,{'x':x})
        compared+=1
    bad=['x/2','x+','()','x**1','3 4','x==x','x = ','01','4294967296','x'*513,'a + '*66+'b']
    for case in bad:launch([work/'opt'],(case+'\n').encode(),65)
    print(json.dumps(dict(generated=1200,edge_cases=9,vm_native=len(rows),checked=len(vectors)*len(rows),
         overflow=overflow,proved=success,unknown=unknown,smaller=smaller,invalid=len(bad),compiler_cross_checks=compared,
         program_sha256=hashlib.sha256((work/'opt').read_bytes()).hexdigest(),seed=29181218),indent=2))
