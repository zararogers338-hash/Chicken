"""Run the original VM, cold CHN3 and feedback-enabled CHN3 on the same input."""
from pathlib import Path
import os
import re
import subprocess as sp
import tempfile

ROOT=Path(__file__).resolve().parents[1]
KUN=ROOT/'bin/kun'
VM=ROOT/'seed/egg-system'


def run(*cmd,data=b'',check=True,**flags):
    result=sp.run(cmd,input=data,capture_output=True,timeout=90,
                  cwd=work,env=dict(env,**flags))
    if check and result.returncode:
        raise AssertionError((cmd,result.returncode,result.stderr[-800:]))
    return result.returncode,result.stdout,result.stderr


def test(name,src,expected,*,data=b'',fault=None,require=(),counts=None,checked=False):
    path=work/(name+'.kun')
    path.write_text(src)
    ref=work/(name+'.cvm')
    flags=['--checked'] if checked else []
    run(KUN,'bytecode',*flags,path,ref)
    baseline=run(VM,ref,data=data,check=False)
    assert baseline[1]==expected,(name,baseline)
    if fault:
        assert baseline[0]==70 and fault in baseline[2],baseline
    else:
        assert baseline[0]==0 and not baseline[2],baseline
    for mode in ('off','on'):
        elf=work/(name+'.'+mode)
        _,_,log=run(KUN,'build','--b29','--opt-stats',*flags,path,elf,
                    KUN_HOT_ARRAYS=mode,KUN_HOT_RECORDS=mode,KUN_HOT_TRACE='1')
        rc,output,err=run(elf,data=data,check=False)
        events=re.findall(rb'B29 hot (\w+)(?: \d+)?\n',err)
        clean=re.sub(rb'B29 hot \w+(?: \d+)?\n',b'',err)
        assert (rc,output,clean)==baseline,(name,mode,baseline,(rc,output,clean))
        if mode=='off':
            assert not events
        else:
            assert all(entry in events for entry in require),(name,events[:30],log[-500:])
            for key,n in (counts or {}).items():
                assert events.count(key)==n,(name,key,n,events[:50])
    print('PASS',name,sorted(set(events)),flush=True)


with tempfile.TemporaryDirectory(prefix='objects2917-') as temp:
    work=Path(temp)
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
    env.update(KUN_CACHE_DIR=str(work/'cache'),KUN_NO_CACHE='1',KUN_NATIVE_BACKEND='register')
    chase='''
fn chase(edges:ints,start:int,n:int)->int {
    let k=0
    while k<n {
        start=edges[start]
        k=k+1
    }
    return start
}
fn main(){
    let edges=array(int,3)
    edges[0]=1
    edges[1]=2
    let k=0
    let cap=int(read())
    let result=0
    while k<cap {
        result=result+chase(edges,0,5)
        k=k+1
    }
    println(result)
}
'''
    test('cold',chase,b'14\n',data=b'\x07',counts={b'chain':0})
    test('threshold',chase,b'24\n',data=b'\x0c',counts={b'chain':5})
    test('scalar','''
fn count(n:int)->int {
    if n<2 {return n}
    return count(n-1)+count(n-2)
}
fn main(){println(count(17))}
''',b'1597\n',require=[b'chain'])
    test('recursive','''
fn add(a:ints,k:int,depth:int)->int{
    if depth==0{return a[k]}
    let t=add(a,k,depth-1)
    a[k]=t+2
    return a[k]
}
fn main(){
    let a=array(int,2)
    println(add(a,1,72))
    println(add(a,1,210))
    println(a[1])
}
''',b'144\n564\n564\n',require=[b'chain',b'undo'],checked=True)
    # If an aliased store is replayed twice, the predicate becomes false and
    # the original E0302 disappears. Testing the fault proves restoration.
    test('alias','''
fn step(left:ints,right:ints)->int {
    let i=0
    while i<1 {
        left[0]=left[0]+1
        i=i+1
    }
    if right[0]==8 {return right[9]}
    return left[0]
}
fn main(){
    let a=array(int,1)
    let j=0
    while j<8 {
        println(step(a,a))
        j=j+1
    }
}
''',b'1\n2\n3\n4\n5\n6\n7\n',fault=b'E0302',require=[b'undo'])
    # A failed 257th store must restore all prior writes in reverse,
    # including repeated writes through the same backing-store alias.
    test('log_capacity','''
fn update(a:ints,b:ints,n:int)->int{
    let i=0
    while i<n {
        a[0]=b[0]+1
        i=i+1
    }
    return b[0]
}
fn main(){
    let a=array(int,20000)
    let k=0
    while k<9 {
        let size=1
        if k==7 {size=256}
        if k==8 {size=257}
        update(a,a,size)
        k=k+1
    }
    println(a[0])
}
''',b'520\n',counts={b'chain':1,b'undo':1})
    test('suffix','''
fn move(a:ints,b:ints,k:int){
    a[k]=a[k]+1
    b[0]=b[0]+a[k]
}
fn task(n:int)->int{
    let a=array(int,4)
    let b=array(int,2)
    let i=0
    while i<n {move(a,b,i%4);i=i+1}
    if n==12 {println(b[0])}
    return b[0]
}
fn main(){
    let i=0
    let total=0
    while i<12 {total=total+task(i+1);i=i+1}
    println(total)
}
''',b'24\n124\n',require=[b'suffix',b'undo'])
    test('records','''
struct item {x:int,y:int}
struct group {a:item,b:item}
fn make()->item{return new item(3,7)}
fn both()->group{return new group(make(),make())}
fn main(){
    let keep=both()
    keep.a.x=20
    let j=0
    let tally=0
    while j<1200{
        let r=both()
        r.a.x=j
        tally=tally+r.b.x+r.a.y
        j=j+1
    }
    kfc()
    println(tally)
    println(keep.a.x+keep.b.x)
}
''',b'12000\n23\n',require=[b'hot'])
