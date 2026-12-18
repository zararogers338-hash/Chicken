#!/usr/bin/env python3
"""Run wide-heap diagnostics against the system VM and both KFC strategies."""
import os,re,subprocess as sp,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import kfc_abi as K

# Each pass writes at least one word per 4096-byte page in the overlapping
# 10.5M-element prefixes. Record real RSS, not the ELF's virtual reservation.
TOUCH="""fn main() {
    let x = array(int,10500000)
    let y = array(int,10600000)
    let z = array(int,10900000)
    let i = 0
    while i < 10500000 {
        x[i]=i+2
        y[i]=i+3
        z[i]=i+5
        i=i+512
    }
    x[10499999]=23
    y[10599999]=29
    z[10899999]=31
    kfc()
    println(x[10499999]+y[10599999]+z[10899999])
    println(blocks())
    println(cells())
    println(arena())
    println(peak())
    println(cycles())
    println(autos())
    x=z
    y=z
    kfc()
    println(blocks())
    println(swept())
    let t=array(int,20600000)
    println(t[0]+t[10499999]+t[10500006])
    println(t[20599999]+x[10899999]+y[10899999])
    println(blocks())
    println(cells())
    println(arena())
}"""
RESIZE="""fn main() {
    let a=array(int,10000000)
    a[0]=11
    a[9999999]=71
    a=resize(a,12000000)
    kfc()
    println(a[0]+a[9999999]+a[10000000]+a[11999999])
    println(blocks())
    println(cells())
    println(peak())
}"""
# The first old scalar array is pinned; its tail neighbour is released.
DROP="""fn main() {
    let pin=array(int,11000000)
    pin[10999999]=47
    let tail=array(int,12000000)
    tail[11999999]=127
    tail=pin
    kfc()
    let fresh=array(int,12000000)
    println(pin[10999999]+tail[10999999]+fresh[11999999])
    println(cells())
    println(peak())
}"""
EXPECTED=b'83 3 32000018 32000018 32000018 3 2 1 2 0 62 2 31500012 32000018'.split()
TRACE={'KUN_KFC_HEAP_TRACE':'1'}
COMPAT={'KUN_KFC_HEAP':'preview15'}
FIXED={'KUN_KFC_HEAP':'fixed'}


def check(d):
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
    env.update(KUN_NATIVE_BACKEND='register',KUN_CACHE_DIR=str(d/'cache'))
    kun=ROOT/'bin/kun'
    vm=ROOT/'seed/egg-system'
    def call(*cmd,flags=None,data=b'',rc=0):
        p=sp.run(cmd,cwd=d,input=data,capture_output=True,env={**env,**(flags or {})},timeout=90)
        assert p.returncode==rc,(cmd,p.returncode,p.stdout[:160],p.stderr[-540:])
        return p.stdout,p.stderr
    def targets(name,text,gens=('0','1')):
        src=d/(name+'.kun')
        src.write_text(text+'\n')
        cvm=src.with_suffix('.cvm')
        call(kun,'bytecode',src,cvm)
        apps=[[vm,cvm]]
        for gen in gens:
            app=d/(name+'-'+gen)
            _,log=call(kun,'build','--b29','--opt-stats',src,app,flags={'KUN_KFC3':gen})
            assert re.search(rb'\bgc_sites=[1-9]',log),log
            if gen=='1':assert re.search(rb'\bkfc3_sites=[1-9]',log),log
            apps.append([app])
        return apps
    def rss(cmd,want):
        mem=d/'rss'
        out,log=call('/usr/bin/time','-o',mem,'-f','%M',*cmd,flags=TRACE)
        assert out.split()==want,(cmd,out,log)
        return int(mem.read_text()),log
    def array(n):
        return f'fn main() {{let a=array(int,{n});a[{n-1}]=79;kfc();println(a[{n-1}])}}'
    assert K.ABI_VERSION==4 and K.HEAP_END==34078720 and K.BITMAP==K.HEAP_END
    assert K.VM_CELLS-K.BITMAP==524288
    tiny=targets('tiny',array(2))
    edge=targets('edge',array(33554424))
    touched=targets('three',TOUCH)
    assert call(*touched[0])[0].split()==EXPECTED
    for cmd in edge:assert call(*cmd)[0]==b'79\n'
    for index,cmd in enumerate(touched[1:],1):
        small,_=rss(tiny[index],[b'79'])
        sparse,log=rss(edge[index],[b'79'])
        assert b'grow capacity_mib=256' in log
        cost,log=rss(cmd,EXPECTED)
        assert re.findall(rb'grow capacity_mib=(\d+)',log)==[b'128',b'256'],log
        assert b'E0305' in call(*cmd,flags=COMPAT,rc=70)[1]
        print(f'PASS {cmd[0].name} peak RSS KiB: tiny={small}, sparse max={sparse}, page-stride={cost}')
    for cmd in targets('resized',RESIZE):
        assert call(*cmd)[0].split()==b'82 1 12000006 22000012'.split()
    for cmd in targets('release',DROP):
        out,log=call(*cmd,flags=TRACE)
        assert out.split()==b'94 23000012 23000012'.split(),(out,log)
        if len(cmd)==1:
            release=re.search(rb'trim advised_bytes=(\d+) status=(released|retained)',log)
            assert release and 95990000<=int(release[1])<=96000048,log
            print('PASS',release[0].decode())
    for cmd in targets('overflow',array(33554425)):
        assert b'E0305' in call(*cmd,rc=70)[1]
    for cmd in targets('index','fn main(){let a=array(int,11000000);println(a[11000000])}'):
        assert b'E0302' in call(*cmd,rc=70)[1]
    # The std.os service buffer is allocated above the legacy VM ceiling.
    io="""import std.os
fn main() {
    let pin=array(int,11000000)
    pin[10999999]=13
    println(os.pid()>0)
    println(pin[10999999])
}"""
    for cmd in targets('hostio',io):
        assert call(*cmd)[0].split()==[b'true',b'13']
    for cmd in targets('limit',array(3145720)):
        assert call(*cmd,flags=COMPAT)[0]==b'79\n'
        assert b'E0305' in call(*cmd,flags=FIXED,rc=70)[1]
    # Old hosts never advertise the high bitmap and must fail cleanly.
    assert b'E0305' in call(ROOT/'seed/egg',edge[0][1],rc=70)[1]
    print('PASS exact 256 MiB ceiling, compatibility limits, resize, GC and oversized rejection')
    (d/'lens.kun').write_text('pub fn last(a: ints)->int {return a[len(a)-1]}\n')
    main=d/'use.kun'
    main.write_text('import local.lens\nfn main(){let a=array(int,11000000);a[10999999]=39;kfc();println(lens.last(a))}\n')
    for mode in ([],['--checked']):
        _,log=call(kun,'build','--b29','--opt-stats','--force',*mode,main,d/'linked')
        assert re.search(rb'\blinked_helpers=[1-9]',log)
        assert call(d/'linked')[0]==b'39\n'
    # Genuine object from this frontend against each previous layout header.
    unit=d/'wide.cho'
    call(kun,'object',d/'tiny.kun',unit)
    for marker in (1262895922,1262895923,1262895924):
        src=d/'other.feed'
        src.write_text('LIT 100000\nSTORE 0\nLIT 524289\nSTORE 2\nJMP start\n'
                       f'LIT {marker}\nLABEL start\nHALT 0\n')
        other=d/'other.cho'
        call(ROOT/'bin/chicken','object','--force',src,other)
        for pair in ((unit,other),(other,unit)):
            answer=call(ROOT/'bin/chicken-link',data=b''.join(f.read_bytes() for f in pair),rc=65)
            assert answer==(b'',b'LINK 5\n'),answer
    print('PASS checked and ordinary linked readers, six mixed-layout rejections')


if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='kun-addr16-') as td:check(Path(td))
