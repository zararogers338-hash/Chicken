"""Per-site JSON arena, lifetime proof, full parsing and branch diagnostics."""
from pathlib import Path
import os,re,subprocess as sp,tempfile
root=Path(__file__).resolve().parents[1]
kun=root/'bin/kun'
vm=root/'seed/egg-system'
program=r'''
import std.json
import std.string
fn total(data: strs) {
    let i=0
    let sum=0
    while i<1800 {
        match json.parse(data[i%6]) {
            Ok(a) => {
                match json.parse(data[(i+1)%6]) {
                    Ok(b) => {
                        match json.int(b,json.get(b,0,"x")) {
                            Ok(n) => {sum=sum+n}
                            Err(e) => {println(e);exit(1)}
                        }
                    }
                    Err(why) => {println(why);exit(1)}
                }
                match json.int(a,json.get(a,0,"x")) {
                    Ok(n) => {sum=sum+2*n}
                    Err(e) => {println(e);exit(1)}
                }
            }
            Err(why) => {println(why);exit(1)}
        }
        i=i+1
    }
    println(sum)
}
fn main() {
    let rows=array(string,6)
    rows[0]="{\"x\":7}"
    rows[1]="{\"a\":[null],\"x\":19}"
    rows[2]="{\"a\":true,\"b\":\"\\ud83d\\udc14\",\"x\":-33}"
    rows[3]="{\"a\":0.5,\"b\":null,\"x\":197}"
    rows[4]=string.concat("{\"x\":5,\"body\":\"LONG","LONG\"}")
    rows[5]="{\"x\":6,\"y\":[{\"z\":-3}]}"
    total(rows)
}
'''.replace('LONG','z'*198)
retained=r'''
import std.json
fn decode(s: string) -> json_doc {
    match json.parse(s) {
        Ok(x) => return x
        Err(err) => {println(err);exit(17)}
    }
}
fn main() {
    let first=decode("{\"x\":27}")
    let i=0
    while i<1030 {
        let other=decode("{\"x\":3}")
        if json.size(other,0) != 1 { exit(19) }
        i=i+1
    }
    match json.int(first,json.get(first,0,"x")) {
        Ok(n) => println(n)
        Err(why) => {println(why);exit(21)}
    }
}
'''
errors=r'''
import std.json
fn main() {
    let i=0
    let z=array(string,6)
    z[0]="{\"x\":27}"
    z[1]="{\"x\":123,\"a\":23,\"\\u0061\":24}"
    z[2]="{\"x\":null}"
    z[3]="{\"x\":0.25}"
    z[4]="{\"x\":9223372036854775808}"
    z[5]="{\"a\":[3,],\"x\":-1}"
    while i<73 {
        match json.parse(z[i%6]) {
            Ok(d) => {
                match json.int(d,json.get(d,0,"x")) {
                    Ok(y) => println(y)
                    Err(why) => println(why)
                }
            }
            Err(err) => println(err)
        }
        i=i+1
    }
}
'''

with tempfile.TemporaryDirectory() as td:
    d=Path(td)
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
    env.update(KUN_NATIVE_BACKEND='register',KUN_CACHE_DIR=str(d/'cache'))
    def run(*cmd,flags=None):
        p=sp.run(cmd,capture_output=True,env=dict(env,**(flags or {})),cwd=d,timeout=30)
        assert p.returncode==0,(cmd,p.returncode,p.stderr[:700])
        return p.stdout,p.stderr
    run("cc","-Wall","-Wextra","-Werror","-std=c11","-O2",root/"tests/arena299.c",
        root/"seed/json24.c",root/"seed/kfc_heap.c","-o",d/"arena")
    out,_=run(d/'arena')
    print(out.decode(),end='')
    expected=(str(sum([7,19,-33,197,5,6])*3*300)+'\n').encode()
    for k,src,sites,want in [('nested',program,2,expected),('return',retained,0,b'27\n'),
                              ('malformed',errors,1,None)]:
        f=d/(k+'.kun')
        f.write_text(src)
        run(kun,'bytecode',f,k+'.cvm')
        oracle,err=run(vm,k+'.cvm')
        assert not err
        if want is not None: assert oracle==want,(k,oracle[:100],want)
        else: assert oracle.count(b'\n')==73 and b'invalid integer' in oracle and oracle.endswith(b'27\n')
        for j,flags in enumerate(({},dict(KUN_KFC3='1'),dict(KUN_JSON_ARENA='off'),
                                  dict(KUN_JSON_SMALL='off'),dict(KUN_REFERENCE='1'))):
            app=d/(k+str(j))
            _,log=run(kun,'build','--b29','--opt-stats',f,app,flags=flags)
            found=int(re.search(rb'\bjson_arena_sites=(\d+)',log)[1])
            assert found==(0 if j in (2,3) else sites),(k,flags,found,log[:700])
            assert run(app)==(oracle,b''),(k,flags)
    print("PASS: two concurrent JSON arenas, immutable outputs, growth across 255 bytes, escaping return, malformed text and VM parity.")
