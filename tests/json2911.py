"""Differential JSON shape sharing, parser switches and independent capabilities."""
import os
from pathlib import Path
import re
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

root=Path(__file__).resolve().parents[1]
kun=root/'bin/kun'
vm=root/'seed/egg-system'
program=r'''
import std.json
fn main() {
    let rows=array(string,8)
    rows[0]="{\"a\":9,\"nested\":[true,{\"v\":10}]}"
    rows[1]="{\"a\":51,\"nested\":[false,{\"v\":-9876543210}]}"
    rows[2]=" { \"\\u0061\":0,\"nested\":[true,{\"v\":4}]} "
    rows[3]="{\"nested\":[false,{\"v\":-6}],\"a\":4}"
    rows[4]="{\"a\":9,\"nested\":[true,{\"v\":1.2}]}"
    rows[5]="{\"a\":9,\"nested\":[true,{\"v\":9223372036854775808}]}"
    rows[6]="{\"a\":9,\"nested\":[true,{\"v\":01}]}"
    rows[7]="{\"a\":9,\"nested\":[true,{\"v\":5,\"\\u0076\":4}]}"
    let i=0
    while i<24 {
        match json.parse(rows[i%8]) {
            Ok(doc) => {
                let row=json.get(doc,0,"nested")
                if json.size(doc,row)!=2 { exit(27) }
                let item=json.at(doc,row,1)
                match json.int(doc,json.get(doc,item,"v")) {
                    Ok(x) => { println(x) }
                    Err(problem) => { println(problem) }
                }
            }
            Err(why) => { println(why) }
        }
        i=i+1
    }
}
'''
with TemporaryDirectory() as tmp:
    d=Path(tmp)
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
    env.update(KUN_NATIVE_BACKEND='register',KUN_CACHE_DIR=str(d/'cache'))
    def run(*cmd,data=b'',**opts):
        p=sp.run(cmd,input=data,capture_output=True,cwd=d,env=dict(env,**opts),timeout=60)
        assert not p.returncode,(cmd,p.returncode,p.stdout[:120],p.stderr[-600:])
        return p.stdout,p.stderr
    run('cc','-std=c11','-O2','-Wall','-Wextra','-Werror',root/'tests/json2911.c',
        root/'seed/kfc_heap.c','-o',d/'runtime')
    print(run(d/'runtime')[0].decode(),end='')
    src=d/'shapes.kun'
    src.write_text(program,encoding='utf8')
    run(kun,'bytecode',src,d/'reference.cvm')
    oracle=run(vm,d/'reference.cvm')
    assert oracle[0].startswith(b'10\n-9876543210\n4\n-6\n') and not oracle[1]
    assert len(oracle[0].splitlines())==24
    def check(log,shape,simd):
        counts=dict(re.findall(rb'(\w+)=(\d+)',log))
        assert int(counts[b'compact_parse'])==1
        assert int(counts[b'json_shape_sites'])==shape and int(counts[b'json_simd_sites'])==simd
    for shape,simd in [(1,1),(1,0),(0,1),(0,0)]:
        for collector in ('0','1'):
            app=d/'native'
            _,log=run(kun,'build','--b29','--force','--opt-stats',src,app,
                      KUN_KFC3=collector,KUN_JSON_SHAPES='on' if shape else 'off',
                      KUN_JSON_SIMD='on' if simd else 'off')
            check(log,shape,simd)
            assert run(app)==oracle
    print('PASS: VM parity on nested documents, reordered and escaped names, parse and integer diagnostics, all 8 native combinations.')
    chh=run(root/'bin/kun-front',data=src.read_bytes())[0]
    feed=run(root/'bin/kun-high',data=chh)[0]+(root/'view/aviary.feed').read_bytes()
    (d/'unit.chh').write_bytes(chh)
    (d/'unit.feed').write_bytes(feed)
    image=(root/'seed/egg-app').read_bytes()
    for shape,simd in [(0,1),(1,0),(0,0)]:
        runtime=image
        for attached,marker in [(shape,b'KUN2911_SHAPES_V1'),(simd,b'KUN2911_SIMD_V1')]:
            assert runtime.count(marker)==1
            if not attached: runtime=runtime.replace(marker,b'?'*len(marker))
        (d/'template').write_bytes(runtime)
        elf,log=run(sys.executable,'-I','-B',root/'tools/kun_native.py','--b29','--from-feed',
                    d/'template',d/'unit.feed','--kun',d/'unit.chh','--stats')
        check(log,shape,simd)
        app=d/'fallback'
        app.write_bytes(elf)
        app.chmod(0o755)
        assert run(app)==oracle
    print('PASS: missing shape and SIMD runtime markers independently select compatible calls.')
