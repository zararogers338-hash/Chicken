#!/usr/bin/env python3
"""Build and exercise the large KFC compiler in isolation from the default one."""
import argparse
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PY = [sys.executable, '-I', '-B']
CASES = {
    'three': """fn main() {
  let a = array(float,1000000)
  let b = array(float,1000000)
  let c = array(float,1000000)
  a[999999] = 1.25
  b[999999] = 2.5
  c[999999] = 3.0
  kfc()
  println(a[999999]+b[999999]*c[999999])
  println(blocks())
  println(cells())
  println(arena())
  println(peak())
  println(cycles())
  println(autos())
  println(swept())
}""",
    'edge': """fn main() {
  let a = array(int,3145720)
  a[3145719] = 37
  kfc()
  println(a[3145719])
  println(cells())
  println(arena())
}""",
    'bad': """fn main(){let a = array(int,3145721);println(len(a))}""",
    'bounds': """fn main(){let a = array(int,1000000);println(a[1000000])}""",
    'gap': """fn main() {
  let left = array(int,1100000)
  let right = array(int,1100000)
  let pin = array(int,16)
  left[123] = 100
  right[1099999] = 200
  pin[0] = 55
  left = pin
  right = pin
  kfc()
  println(blocks())
  println(swept())
  let merged = array(int,2199999)
  println(merged[123])
  println(merged[2199998])
  println(left[0]+right[0])
  println(cells())
  println(arena())
  println(peak())
}""",
    'resize': """fn main() {
  gcstep(1)
  let a = array(int,1150000)
  a[1149999] = 123
  a = resize(a,1500000)
  kfc()
  println(a[1149999])
  println(a[1499999])
  println(blocks())
  println(cells())
  println(peak())
  println(swept())
  println(cycles())
  println(autos())
}""",
    'overflow': 'fn main(){let a=array(int,9223372036854775807i);println(len(a))}',
    'pressure': """fn main() {
    let a=array(int,2000000)
    a[1999999]=7
    let b=array(int,1200000)
    println(a[1999999]+b[0])
}""",
    'high': """fn main() {
    let a = array(int,1100000)
    let b = array(string,5)
    b[3] = "alive"
    kfc()
    gcstep(1)
    b[4] = "survives"
    let c = array(int,20)
    c[9] = 64
    kfc()
    println(b[3])
    println(b[4])
    println(a[0]+c[9])
}"""
}
EXPECTED = {
    'three': '8.75 3 3000018 3000018 3000018 1 0 0',
    'edge': '37 3145726 3145726',
    'gap': '1 2 0 0 110 2200027 2200034 2200034',
    'resize': '123 0 1 1500006 2650012 1 2 1',
    'high': 'alive survives 64',
}
FAIL = {'bad': 'E0305', 'bounds':'E0302', 'overflow':'E0305', 'pressure':'E0305'}


def check(work,large):
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
    env.update(KUN_CACHE_DIR=str(work/'cache'),KUN_NATIVE_BACKEND='register')
    def run(*args,data=b'',want=0,flags=None):
        p=sp.run(args,cwd=work,env={**env,**(flags or {})},input=data,capture_output=True,timeout=180)
        if p.returncode!=want:
            raise AssertionError((args,p.returncode,p.stdout[-240:],p.stderr[-920:]))
        return p.stdout,p.stderr
    if large is None:
        large=work/'large'
        run(*PY,ROOT/'tools/kfc_profile.py',large)
    run(*PY,ROOT/'tools/kfc_abi.py','--check')
    run(*PY,large/'tools/kfc_abi.py','--check')
    assert (large/'seed/egg').read_bytes()==(ROOT/'seed/egg').read_bytes()
    assert b'KUN271_GC:KFC/2/' in (large/'seed/egg-app').read_bytes()
    assert b'KUN271_GC:KFC/4/' in (ROOT/'seed/egg-app').read_bytes()
    kun=large/'bin/kun'
    for name,src in CASES.items():
        path=work/(name+'.kun')
        path.write_text(src+'\n')
        cvm=work/(name+'.cvm')
        run(kun,'bytecode',path,cvm)
        ok=name in EXPECTED
        status=0 if ok else 70
        reference,diag=run(ROOT/'seed/egg',cvm,want=status)
        if ok:assert reference.split()==EXPECTED[name].encode().split(),(name,reference)
        else:assert FAIL[name].encode() in diag,(name,diag)
        for gen in ('0','1'):
            app=work/(name+'-'+gen)
            _,build=run(kun,'build','--b29','--opt-stats',path,app,flags={'KUN_KFC3':gen})
            assert re.search(rb'\bgc_sites=[1-9]',build),build
            if gen=='1':assert re.search(rb'\bkfc3_sites=[1-9]',build),build
            actual,message=run(app,want=status)
            assert actual==reference and message==diag,(name,gen,actual,message,diag)
        print('PASS',name,'bare seed = KFC2 = KFC3')
    source=work/'three.kun'
    default=work/'default'
    run(ROOT/'bin/kun','build','--b29',source,default)
    assert b'E0305' in run(default,want=70,flags={'KUN_KFC_HEAP':'fixed'})[1]
    # The old template has enough VM cells, but its KFC calls must not be used.
    typed=work/'typed.chh'
    typed.write_bytes(run(large/'bin/kun-front',data=source.read_bytes())[0])
    feed=work/'core.feed'
    feed.write_bytes(run(large/'bin/kun-high',data=typed.read_bytes())[0]+
                     (large/'view/aviary.feed').read_bytes())
    image,log=run(*PY,large/'tools/kun_native.py','--b29','--from-feed',
                  ROOT/'seed/egg-app',feed,'--kun',typed,'--stats')
    assert re.search(rb'\bgc_sites=0\b',log) and re.search(rb'\bnum_regions=0\b',log),log
    old=work/'old'
    old.write_bytes(image)
    old.chmod(0o755)
    assert run(old)[0].split()==EXPECTED['three'].encode().split()
    print('PASS standard heap unchanged, mismatched runtime replays Feed')
    # Genuine CHO1 objects from each compiler. Either linker must reject
    # a mixed stream before relocation or any output.
    objects=[]
    for index,root in enumerate((ROOT,large)):
        obj=work/f'unit{index}.cho'
        run(root/'bin/chicken','object',typed,obj)
        objects.append(obj.read_bytes())
    for root in (ROOT,large):
        for order in (objects,objects[::-1]):
            answer,err=run(root/'bin/chicken-link',data=b''.join(order),want=65)
            assert not answer and err==b'LINK 5\n',(answer[:16],err)
    print('PASS both CHO1 linkers reject mixed heap layouts in both orders')
    # The V1 C harnesses used data-end as their minimum storage. V2 metadata
    # lives after data, so provide a complete VM backing store in these probes.
    for stem in ('kfc294','edge298','gap2912'):
        src=(ROOT/'tests'/(stem+'.c')).read_text()
        src=src.replace('../seed/kfc_heap.h','kfc_heap.h').replace('[KFC_HEAP_END]','[KFC_VM_CELLS]')
        (work/'probe.c').write_text(src)
        run('gcc','-std=c11','-O2','-Wall','-Werror','-I',large/'seed',work/'probe.c',
            large/'seed/kfc_heap.c',large/'seed/json24.c','-o',work/'probe')
        run(work/'probe')
    print('PASS no-write refusal, 64 card alignments, nursery edges, large pinned tail')
    # The old 19-bit key offset must not alias a valid low key modulo 2^19.
    (work/'identity.c').write_text('''#include <assert.h>
#include "kfc_heap.h"
typedef kfc_cell cell;
enum { INDEX_CAP = 8191 };
#include "map_adapt.inc"
int main(void) {
    uint32_t memo[ID_WORDS]={0};
    cell low=KFC_FIRST_BLOCK+KFC_LENGTH_OFFSET_IN_CELLS, high=low+(1u<<19);
    identity_set(memo,low,11);
    identity_set(memo,high,47);
    assert(identity_slot(memo,low)==11);
    assert(identity_slot(memo,high)==0);
    return 0;
}
''')
    run('gcc','-std=c11','-O2','-Wall','-Werror','-I',large/'seed',work/'identity.c','-o',work/'identity')
    run(work/'identity')
    print('PASS high-address dictionary key bypasses the V1 identity memo')


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--large',type=Path,help='reuse a matching isolated installation')
    args=cli.parse_args()
    with tempfile.TemporaryDirectory(prefix='kfc-2914-') as d:
        check(Path(d),args.large.resolve() if args.large else None)


if __name__=='__main__':
    main()
