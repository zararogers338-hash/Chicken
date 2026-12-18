"""Preview 8 private-document ABI, byte-width transition and KFC guards."""
from pathlib import Path
import os, subprocess as sp, tempfile
root=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as td:
    exe=Path(td)/'heap'
    sp.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-O2',root/'tests/small298.c',
            root/'seed/json24.c',root/'seed/kfc_heap.c','-o',exe],check=True,timeout=45)
    out=sp.check_output([exe], timeout=20)
    assert out==(root/'benchmarks/preview8/heap.txt').read_bytes(),out
    print('PASS: compact JSON P7/P8 sizes and blocks, shared Ok, 255/256-byte boundary, lazy diagnostics and exact rollback.')
    kun=root/'bin/kun'
    code=r'''import std.json
fn main() {
    match json.parse("{\"word\":\"xyz\",\"num\":17}") {
        Ok(doc) => {
            match json.int(doc,json.get(doc,0,"word")) {
                Ok(unused) => exit(11)
                Err(why) => {
                    match json.int(doc,json.get(doc,0,"num")) {
                        Ok(v) => println(v)
                        Err(err) => exit(12)
                    }
                    println(why)
                }
            }
            match json.int(doc,-1) {
                Ok(unused2) => exit(13)
                Err(why2) => println(why2)
            }
        }
        Err(e) => exit(14)
    }
}
'''
    src=Path(td)/'check.kun'
    src.write_text(code)
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
    expected=b'17\nexpected JSON number\nexpected JSON number\n'
    for flags in ({},{'KUN_KFC3':'1'},{'KUN_JSON_SMALL':'off'},{'KUN_JSON_COMPACT':'off'}):
        subenv=dict(env,**flags)
        sp.run([kun,'build','--force','--b29',src,exe],env=subenv,cwd=td,check=True,capture_output=True,timeout=30)
        assert sp.check_output([exe],env=subenv,cwd=td,timeout=10)==expected
    print('PASS: canonical integer errors survive a later successful read with compact P8/P7, public layout and generational collector.')

