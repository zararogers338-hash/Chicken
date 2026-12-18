"""Byte-for-byte checks against CHV1, plus a live KFC3 evacuation."""
from pathlib import Path
import os
import re
import subprocess as sp
import tempfile

root=Path(__file__).resolve().parents[1]
kun=root/'bin/kun'
def run(*cmd,data=b'',flags=None,ok=True):
    p=sp.run(cmd,cwd=d,env=dict(env,**(flags or {})),input=data,capture_output=True,timeout=45)
    if ok and p.returncode:
        raise AssertionError((cmd,p.returncode,p.stderr[:700]))
    return p.returncode,p.stdout,p.stderr

def build(src,expected,**flags):
    app=d/('program'+str(len(list(d.glob('program*')))))
    _,_,log=run(kun,'build','--b29','--opt-stats',src,app,flags=flags)
    stats={s:int(v) for s,v in re.findall(r'(\w+)=(\d+)',log.decode())}
    assert stats['packed_strings']==expected,(src,expected,log[-500:])
    if expected:
        assert stats['packed_reads']>0
    return app

def check(src,expected,samples=(b'',)):
    if isinstance(src,str):
        (d/'sample.kun').write_text(src)
        src=d/'sample.kun'
    (d/'ref.cvm').unlink(missing_ok=True)
    run(kun,'bytecode',src,d/'ref.cvm')
    refs=[run(root/'seed/egg-system',d/'ref.cvm',data=data,ok=False) for data in samples]
    for mode,fmt in [('0','on'),('1','on'),('1','off')]:
        app=build(src,expected if fmt=='on' else 0,KUN_KFC3=mode,KUN_STRING_COMPACT=fmt)
        for data,ref in zip(samples,refs):
            got=run(app,data=data,ok=False)
            assert got==ref,(src,mode,fmt,data,repr(got)[:200],repr(ref)[:200])

with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp)
    env={k:v for k,v in os.environ.items() if not k.startswith('KUN_')}
    env['KUN_CACHE_DIR']=str(d/'cache')
    run('cc','-std=c11','-O2','-Wall','-Wextra','-Werror',root/'tests/strings299.c',
        root/'seed/collection24.c',root/'seed/kfc_heap.c','-o',d/'heap')
    print(run(d/'heap')[1].decode(),end='')
    check(root/'examples/packed299.kun',3)
    check(r'''fn main(){
        let s="🐣\0ABC"
        println(s)
        let i=int(read())-1
        println(int(s[i]))
    }''',1,[bytes([n]) for n in range(10)])
    check('''import std.string
    fn main() {
        let buf=array(byte,10)
        buf[0]=byte(read())
        let raw=freeze(buf,2)
        let joined=string.concat(raw,"Hi")
        println(joined)
    }''',1,(b'A',b'\xf0',b'\xff'))
    check('''fn consume(x:string) { println(x) }
    fn main() {
        let s="passed"
        consume(s)
        let t="alias"
        let p=t
        println(p)
        let a=array(string,1)
        let z="stored"
        a[0]=z
        println(a[0])
    }''',0)
    check('''fn main(){
        let s="observable"
        println(s)
        println(blocks())
    }''',0)
    print('PASS packed literals, freeze, concat, bounds, malformed UTF-8 and escape fallback')
    app=build(root/'tests/strings-move299.kun',2,KUN_KFC3='1',KUN_KFC3_TRACE='1')
    _,out,log=run(app)
    assert out=='2821\nold→young\n鸡🐣!测试\n10\n88\n'.encode(),out
    assert re.search(rb'KFC3 major.*moved=[1-9]',log),log
    print('PASS post-compaction literal, freeze, references and alias')
