"""Quick JSON, detached values, mixed document operands, two collectors."""
from pathlib import Path
import os, subprocess as sp, re, tempfile

root=Path(__file__).resolve().parents[1]
kun=root/'bin/kun'
program=r'''
import std.json
fn decode(s: string) -> json_doc {
    match json.parse(s) {
        Ok(d) => {return d}
        Err(e) => {println(e);exit(31)}
    }
}
fn main() {
    let kept=decode("{\"x\":-1234567,\"a\":91}")
    let other=decode("{\"a\":21,\"x\":43}")
    let rows=array(string,5)
    rows[0]="{\"x\":17,\"a\":0}"
    rows[1]="{\"x\":-2147483650,\"a\":3}"
    rows[2]="{\"x\":0,\"a\":31}"
    rows[3]="{\"a\":51,\"x\":2000}"
    rows[4]="{\"\\u0078\":1,\"a\":7}"
    let i=0
    let total=0
    while i<1700 {
        match json.parse(rows[i%5]) {
            Ok(d) => {
                match json.int(d,json.get(d,0,"x")) {
                    Ok(v) => {total=total+v}
                    Err(why) => {println(why);exit(5)}
                }
            }
            Err(problem) => {println(problem);exit(6)}
        }
        i=i+1
    }
    println(total)
    match json.int(kept,json.get(kept,0,"x")) {
        Ok(n) => {println(n)}
        Err(e) => {println(e)}
    }
    match json.int(kept,json.get(other,0,"x")) {
        Ok(value) => {println(value)}
        Err(bad) => {println(bad)}
    }
}
'''
with tempfile.TemporaryDirectory() as temp:
    d=Path(temp)
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
    env['KUN_CACHE_DIR']=str(d/'cache')
    def run(*args,**flags):
        p=sp.run(args,cwd=d,env=dict(env,**flags),capture_output=True,timeout=60)
        assert not p.returncode,(args,p.returncode,p.stderr[-600:])
        return p.stdout,p.stderr
    run('cc','-O2','-std=c11','-Wall','-Wextra','-Werror',root/'tests/json2912.c',
        root/'seed/kfc_heap.c','-o',d/'heap')
    print(run(d/'heap')[0].decode(),end='')
    src=d/'example.kun'
    src.write_text(program)
    run(kun,'bytecode',src,d/'x.cvm')
    oracle=run(root/'seed/egg-system',d/'x.cvm')
    assert oracle==(f'{(17-2147483650+2000+1)*340}\n-1234567\n91\n'.encode(),b''),oracle
    for mode in ('0','1'):
        for quick,retain in [(1,1),(0,1),(1,0),(0,0)]:
            app=d/('m'+mode+str(quick)+str(retain))
            _,log=run(kun,'build','--b29','--opt-stats',src,app,KUN_KFC3=mode,
                KUN_JSON_QUICK='on' if quick else 'off',KUN_JSON_RETAIN='on' if retain else 'off')
            stats=dict(re.findall(rb'(\w+)=(\d+)',log))
            assert int(stats[b'json_quick_sites'])==2*quick,log
            assert int(stats[b'json_retain_sites'])==retain,log
            assert bool(int(stats[b'json_fused_reads']))==bool(quick),log
            assert run(app)==oracle
    print('PASS: fast parser and detached views, cross-document node identity and GC survival in 8 configurations.')
