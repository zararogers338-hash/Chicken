"""Additional randomized receiver, field, arithmetic and constant probe for P17."""
from pathlib import Path
import random,os,subprocess as sp,tempfile
p=Path(__file__).resolve().parents[1]
env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
r=random.Random(29171218)
def run(*args,packet=b'',**modes):
    x=sp.run(args,cwd=t,input=packet,capture_output=True,timeout=60,env=dict(env,**modes))
    assert x.returncode==0,(x.returncode,x.stderr[-400:])
    return x.stdout,x.stderr
with tempfile.TemporaryDirectory() as tmp:
    t=Path(tmp)
    env['KUN_CACHE_DIR']=str(t/'cache')
    checks=compiled=0
    for b in range(8):
        forms=['x+self.n','self.n-x','(x+self.n)*(x-self.n)','(self.n+x)*3+1',
               'x*2-self.n','x*3+4294967295','self.n*x+2147483647','x+19-self.n']
        code='interface Value {fn eval(self,x:int)->int}\n'
        for j in range(4):
            code+=f'struct Cell{j} {{n:int}}\nimpl Value for Cell{j} {{fn eval(self,x:int)->int {{return {forms[(b+j)%8]}}}}}\n'
        code+='fn main(){\n'
        for j in range(4):
            code+=f'let c{j}=new Cell{j}({j+2})\n'
        code+='let v:Value=c0\nlet i=0\nwhile i<500 {\nlet x=int(read())\n'
        for j in range(4):
            code+=f'if x%4=={j} {{v=c{j}}}\n'
        code+='if i%71==5 {c0.n=x+11;c2.n=x-20;kfc();}\nprintln(v.eval(x))\ni=i+1\n}\n}'
        f=t/'source.kun'
        f.write_text(code)
        run(p/'bin/kun','bytecode','--force',f,'unit.cvm')
        run(p/'bin/kun','build','--force','--b29',f,t/'x',KUN_TIER_TRACE='1')
        for repeat in range(3):
            data=bytes(r.randrange(256) for _ in range(500))
            ref,_=run(p/'seed/egg-system','unit.cvm',packet=data)
            out,log=run(t/'x',packet=data)
            assert out==ref and len(out.splitlines())==500
            checks+=len(out.splitlines())
            compiled+=log.count(b'event=compile ')
    assert compiled>=24
    print(f'PASS {checks} live results matched the VM with randomized types and collections, {compiled} compile events')
