#!/usr/bin/env python3
"""Whole-program checks for growing, dropping and safely reusing KFC capacity."""
from pathlib import Path
import os,re,subprocess as sp,sys,tempfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import kfc_abi as K

LIVE="""fn main() {
    let a = array(int,1000000)
    let b = array(int,1000000)
    let c = array(int,1000000)
    a[999999] = 41
    b[199] = 72
    c[999999] = 38
    kfc()
    println(a[999999]+b[199]+c[999999])
    println(blocks())
    println(cells())
    println(arena())
    println(peak())
    println(autos())
    println(cycles())
    b = a
    c = a
    kfc()
    println(cells())
    println(swept())
    let fresh = array(int,2000000)
    println(fresh[199]+fresh[1999999])
    println(a[999999]+b[999999]+c[999999])
    println(peak())
    println(blocks())
    println(cycles())
}"""
EXPECTED=b'151 3 3000018 3000018 3000018 3 4 1000006 2 0 123 3000018 2 5'.split()
TRACE={'KUN_KFC_HEAP_TRACE':'1'}
FIXED={'KUN_KFC_HEAP':'fixed'}
KUN=ROOT/'bin/kun'
VM=ROOT/'seed/egg-system'


def check(d):
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
    env.update(KUN_NATIVE_BACKEND='register',KUN_CACHE_DIR=str(d/'cache'))
    def call(*cmd,flags=None,data=b'',rc=0):
        p=sp.run(cmd,cwd=d,input=data,capture_output=True,env={**env,**(flags or {})},timeout=60)
        assert p.returncode==rc,(cmd,p.returncode,p.stdout[:120],p.stderr[-480:])
        return p.stdout,p.stderr
    def build(name,text):
        src=d/(name+'.kun')
        src.write_text(text+'\n')
        cvm=src.with_suffix('.cvm')
        call(KUN,'bytecode',src,cvm)
        targets=[[VM,cvm]]
        for gen in ('0','1'):
            app=d/(name+'-'+gen)
            _,log=call(KUN,'build','--b29','--opt-stats',src,app,flags={'KUN_KFC3':gen})
            assert re.search(rb'\bgc_sites=[1-9]',log),log
            if gen=='1':assert re.search(rb'\bkfc3_sites=[1-9]',log)
            targets.append([app])
        return src,targets

    src,targets=build('retained',LIVE)
    cvm=targets[0][1]
    out,err=call(ROOT/'seed/egg',cvm)
    assert not err and out.split()==EXPECTED
    nested=call('sh','-c','exec "$1" 9<"$2"','nested',ROOT/'bin/chicken-interpreter',cvm)
    assert nested==(out,b'')
    assert call(KUN,'run',src)==(out,b'')
    for cmd in targets:
        assert call(*cmd)==(out,b'')
        value,log=call(*cmd,flags=TRACE)
        assert value==out and re.findall(rb'grow capacity_mib=(\d+)',log)==[b'8',b'16',b'24'],log
        if len(cmd)==1:
            release=re.search(rb'trim advised_bytes=(\d+) status=(released|retained)',log)
            assert release and 15000000<int(release[1])<=16000100 and int(release[1])%4096==0,log
            print(release[0].decode())
        assert b'E0305' in call(*cmd,flags=FIXED,rc=70)[1]
    print('PASS 4 -> 8 -> 16 -> 24 MiB, three million elements survive, whole-page trim and zero reuse')

    for n in (524280,524281,3145720,3145721,9223372036854775807):
        text=f'fn main() {{ let x=array(int,{n}i); x[{n-1}i]=19; kfc(); println(x[{n-1}i]) }}'
        _,apps=build(str(n),text)
        for cmd in apps:
            for flags,maximum in (({'KUN_KFC_HEAP':'preview15'},3145720),(FIXED,524280)):
                if n<=maximum:assert call(*cmd,flags=flags)==(b'19\n',b'')
                else:assert b'E0305' in call(*cmd,flags=flags,rc=70)[1]
    for name,text,reason in [
        ('range','fn main(){let x=array(int,1000000);println(x[1000000])}',b'E0302'),
        ('live','fn main(){let x=array(int,2000000);let y=array(int,1200000);println(x[0]+y[1])}',b'E0305')]:
        _,apps=build(name,text)
        for cmd in apps:assert reason in call(*cmd,flags={'KUN_KFC_HEAP':'preview15'},rc=70)[1]
    print('PASS fixed + elastic exact bounds, one past end, overflow and exhausted live set')

    # A foreign template cannot receive elastic native calls. The VM still
    # has the original four million cells for the embedded Feed fallback.
    high=d/'unit.chh'
    high.write_bytes(call(ROOT/'bin/kun-front',data=src.read_bytes())[0])
    feed=d/'unit.feed'
    feed.write_bytes(call(ROOT/'bin/kun-high',data=high.read_bytes())[0]+(ROOT/'view/aviary.feed').read_bytes())
    image=(ROOT/'seed/egg-app').read_bytes()
    assert image.count(K.MARKER)==1
    older=d/'old.runtime'
    older.write_bytes(image.replace(K.MARKER,K.MARKER.replace(b'/4/',b'/1/')))
    program,log=call(sys.executable,'-I','-B',ROOT/'tools/kun_native.py','--b29','--from-feed',
                     older,feed,'--kun',high,'--stats')
    assert b'gc_sites=0 ' in log and b'num_regions=0 ' in log
    old=d/'fallback'
    old.write_bytes(program)
    old.chmod(0o755)
    assert call(old)==(out,b'')
    modules=[]
    for name,path in [('elastic',feed),('classic',high)]:
        obj=d/(name+'.cho')
        call(ROOT/'bin/chicken','object',path,obj)
        modules.append(obj.read_bytes())
    for pair in (modules,modules[::-1]):
        assert call(ROOT/'bin/chicken-link',data=b''.join(pair),rc=65)==(b'',b'LINK 5\n')
    print('PASS mismatched runtime uses Feed, both mixed link orders rejected')


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as td:check(Path(td))
