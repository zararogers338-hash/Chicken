from pathlib import Path
import os,subprocess as sp,tempfile
base="""fn main() {
  let n=int(read())
  let swap=int(read())
  let a=array(float,n)
  let b=array(float,n)
  let c=array(float,n)
  let i=0
  let j=0
  let t=0
  while i<n {
    a[i]=float((i*13)%41+1)/43.0
    b[i]=float((i*7)%47+1)/13.0
    c[i]=float((i*31)%113-72)/13.0
    i=i+1
  }
  if swap==1 { a=b }
  if swap==2 { a=c }
  if swap==3 { b=c }
  let f=1000000000.0
  i=0
  while i<20 {
    f=f*1000000000.0
    i=i+1
  }
  i=0
"""
tail="""
  println(i)
  println(j)
  println(t)
  i=0
  let hash=1u
  while i<n {
     hash=1099511628211u*hash+float.bits(a[i])
     hash=1099511628211u*hash+float.bits(b[i])
     hash=1099511628211u*hash+float.bits(c[i])
     i=i+1
  }
  println(hash)
}
"""
def outer(contents):
 return '  while i<n {\n    '+contents+'\n    i=i+1\n  }\n'
def inner(contents):
 return 'j=i+1\n    while j<n {\n      '+contents+'\n      j=j+1\n    }'
trig='a[i+1]=a[i+1]+b[j]*c[j]'
cases={
 'origin':outer(inner(trig)),
 'scope':outer(inner(trig)+'\n    a[i+1]=c[i]+1.0'),
 'mutbase':outer('t=i\n    j=t+1\n    t=t+2\n    while j<n {\n      a[t]=a[t]+b[j]*c[j]\n      j=j+1\n    }'),
 'cross':outer(inner('a[i+1]=a[i+1]+b[j]*c[j]\n      b[j]=a[i+1]+b[j]')),
 'carry':outer(inner('a[i+1]=a[i+1]+c[j]*b[i]\n      b[i]=a[i+1]+b[i]\n      a[i+1]=b[i]*0.13')),
 'fission':outer(inner('a[i+1]=a[i+1]+c[j]*0.12\n      b[j]=b[j]*c[j]')),
 'independent':outer('a[i]=a[i]*c[i]\n    b[i]=a[i]+b[i]'),
 'dependent':'  i=1\n'+outer('a[i]=a[i-1]*c[i]\n    b[i]=a[i]+b[i]'),
 'division':outer('a[i]=float(i)/(f*f)'),
 'cmp':outer('if f*f > 0.0 { a[i]=float(i)+b[i] }'),
 'zero':outer('a[i]=f*f*0.0+1.0'),
 'fission_error':outer(inner('a[i+1]=a[i+1]+f*f\n      b[j]=b[j]/float((n-1)-j)')),
 'reverse':'  i=n-1\n  while i>=0 {\n    j=i+(-1)\n    while j>=0 {\n      a[i-1]=a[i-1]+b[j]*c[j]\n      j=j-1\n    }\n    i=i-1\n  }\n',
}
root=Path(__file__).resolve().parents[1]
env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
def run(*args,data=b'',mode='auto'):
    result=sp.run(args,input=data,env=dict(env,KUN_B29_ISA=mode),cwd=d,capture_output=True,timeout=20)
    return result.returncode,result.stdout,result.stderr

total=0
with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp)
    env.update(KUN_CACHE_DIR=str(d/'cache'),KUN_NATIVE_BACKEND='register')
    for case,body in cases.items():
        src=d/(case+'.kun')
        src.write_text(base+body+tail)
        ret,_,err=run(root/'bin/kun','bytecode','--force',src,'scratch.cvm')
        assert ret==0,(case,err[:240])
        packet=[bytes([n,s]) for n in (0,1,2,7,31,67,137) for s in range(4)]
        oracle={p:run(root/'seed/egg-system','scratch.cvm',data=p) for p in packet}
        for mode in ('auto','avx2','scalar'):
            ret,_,err=run(root/'bin/kun','build','--b29','--opt-stats','--force',src,'scratchapp',mode=mode)
            assert ret==0 and b'num_regions=0 ' not in err,(case,mode,err[-680:])
            if case in ('fission','fission_error'):
                assert b'fission=1 ' in err and b'pinned_fp=1 ' in err
            if case=='cross':assert b'fission=0 ' in err
            for p,expect in oracle.items():
                result=run(d/'scratchapp',data=p)
                assert result==expect,(case,mode,p,expect,result)
                total+=1
        print(case,'OK',total,flush=True)
assert total==1092
print('PASS: 1092 VM comparisons, 13 programs, 7 lengths, 4 alias configurations and 3 ISA caps.')
