"""Exercise map growth, ordered dynamic-key prefixes and recovery at the first fault."""
from pathlib import Path
import os, re, subprocess as sp, tempfile

root=Path(__file__).resolve().parents[1]
source=r'''
import std.string
fn series(a: strs, start: int, stop: int, stride: int, period: int, step: int) {
    let m=Map<string,int>()
    let i=start
    while i < stop {
        let k=a[(i*stride)%period]
        m.put(k,m.get(k,17)+step)
        i=i+1
    }
    println(i)
    println(m.len())
    i=0
    while i < len(a) {
        let h=a[i]
        m.put(h,m.get(h,9)-2)
        i=i+1
    }
    kfc()
    i=0
    while i<len(a) { println(m.get(a[i],-99)); i=i+1 }
    println(blocks()); println(cells()); println(arena()); println(peak())
    println(swept()); println(cycles()); println(autos())
}

fn main(){
    let key=read()
    let a=array(string,71)
    let i=0
    while i<len(a) {
        a[i]=string.concat("东\u0000",string.from_int(i%53))
        i=i+1
    }
    a[4]=""
    a[5]=""
    a[61]=a[20]
    kfc()
    println(51)
    if key==65u { series(a,3,1254,17,71,-3) }
    if key==66u { gcstep(1); series(a,3,120,1,71,8) }
    if key==67u { series(a,0,99,1,71,9223372036854775807i-18) }
    if key==68u { series(a,0,99,1,72,1) }
    if key==69u { series(a,1,9,3,0,1) }
    if key==70u { series(a,1,9,9223372036854775807i,7,1) }
    if key==71u { series(a,4,4,1,0,1) }
    if key==72u { series(a,-1,20,1,7,1) }
    if key==73u { series(a,0,21,1,-1,2) }
}
'''.replace(r'\u0000',r'\0')

def expected(start,stop,stride,period,amount):
    a=[i%53 for i in range(71)]
    a[4]=a[5]=-1
    a[61]=a[20]
    m={}
    for i in range(start,stop):
        k=a[(i*stride)%period]
        m[k]=m.get(k,17)+amount
    count=len(m)
    for k in a:
        m[k]=m.get(k,9)-2
    return [51,stop,count]+[m[k] for k in a]

with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp)
    kun=root/'bin/kun'
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_'))}
    env.update(KUN_CACHE_DIR=str(d/'cache'),KUN_NATIVE_BACKEND='register')
    f=d/'dynamic.kun'
    f.write_text(source)
    def run(*args,flags=None,stdin=b'',check=False):
        p=sp.run(args,cwd=d,input=stdin,capture_output=True,env=dict(env,**(flags or {})),timeout=20)
        if check and p.returncode:
            raise AssertionError((args,p.returncode,p.stderr[:800]))
        return p.returncode,p.stdout,p.stderr

    for prefix,flags in (('plain',[]),('checked',['--checked'])):
        run(kun,'bytecode',*flags,f,prefix+'.cvm',check=True)
        cmds=[(root/'seed/egg-system',prefix+'.cvm')]
        for mode in ('on','off'):
            exe=d/(prefix+'-'+mode)
            _,_,log=run(kun,'build',*flags,'--b29','--opt-stats',f,exe,check=True,
                        flags={'KUN_B29_MAP_BATCH':mode,'KUN_B29_MAP_GROW':mode})
            stats=dict(re.findall(r'(\w+)=(\d+)',log.decode()))
            assert int(stats['dynamic_maps'])==(2 if mode=='on' else 0),log
            assert bool(int(stats['rehash_loops']))==(mode=='on'),log
            cmds.append((exe,))
        for letter in b'ABCDEFGHI':
            answers=[run(*cmd,stdin=bytes([letter])) for cmd in cmds]
            assert answers[0]==answers[1]==answers[2], (prefix,letter,answers)
            status,out,err=answers[0]
            if letter in b'CFDHE':
                code={67:b'E0313',70:b'E0313',68:b'E0302',72:b'E0302',69:b'E0304'}[letter]
                assert status==70 and code in err and out==b'51\n',(letter,answers)
            else:
                args={65:(3,1254,17,71,-3),66:(3,120,1,71,8),71:(4,4,1,0,1),73:(0,21,1,-1,2)}[letter]
                assert status==0 and list(map(int,out.split()))[:-7]==expected(*args),(letter,answers)
print('PASS: dynamic map stride and extent, equal keys, NUL, prefix overflow and bounds recovery, 7 GC counters, VM and scalar fallback.')

# Stress the address-keyed, invocation-local cache with repeated immutable
# objects, equal text in distinct objects, empty strings and several resizes.
with tempfile.TemporaryDirectory() as td:
    d=Path(td)
    f=d/'keys.kun'
    f.write_text('''import std.string
fn count(events: strs, lookup: strs, delta: int) {
    let counts=Map<string,int>()
    let i=0
    while i < len(events) {
        let k=events[i]
        counts.put(k, counts.get(k, 0)+delta)
        i=i+1
    }
    println(counts.len())
    i=0
    while i<len(lookup) {
        println(counts.get(lookup[i],0))
        i=i+1
    }
    kfc()
}
fn main() {
    let names=array(string,300)
    let events=array(string,5000)
    let j=0
    while j<len(names) {
        names[j]=string.concat("k-",string.from_int(j%241))
        j=j+1
    }
    names[29]=""
    names[87]=""
    j=0
    while j<len(events) {
        events[j]=names[(j*97)%300]
        j=j+1
    }
    count(events,names,1)
    count(events,names,-3)
}
''')
    labels=[str(j%241) if j not in (29,87) else "" for j in range(300)]
    from collections import Counter
    histogram=Counter(labels[(j*97)%300] for j in range(5000))
    expected=b''.join((str(n)+"\n").encode() for delta in (1,-3)
                      for n in [len(histogram)]+[histogram[k]*delta for k in labels])
    run(kun,'bytecode',f,'case.cvm',check=True)
    assert run(root/'seed/egg-system','case.cvm')==(0,expected,b'')
    for mode in ("on","off"):
        _,_,log=run(kun,'build','--b29','--opt-stats',f,mode,check=True,flags={"KUN_B29_MAP_BATCH":mode})
        assert ('dynamic_maps=1 ' in log.decode())==(mode=="on"),log
        assert run(d/mode)==(0,expected,b'')
print("PASS: invocation-local key identity cache across growth, repeated equal strings and two independent histograms.")

