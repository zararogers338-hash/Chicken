"""JSON lifetime and integer semantics across the VM and both native layouts."""
from pathlib import Path
import json
import os
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parents[1]
KUN = ROOT / 'bin/kun'
VM = ROOT / 'seed/egg-system'


def invoke(*cmd, mode='on', build=False, data=b''):
    p=sp.run(cmd, cwd=d, input=data, env=dict(env,KUN_JSON_COMPACT=mode),
             capture_output=True, timeout=30)
    if build and p.returncode:
        raise AssertionError((cmd,p.returncode,p.stderr[:800]))
    return p.returncode,p.stdout,p.stderr


def verify(name, program, rows, checked=False):
    src=d/(name+'.kun')
    src.write_text('import std.json\n'+program,encoding='utf8')
    flags=['--checked'] if checked else []
    cvm=d/(name+'.cvm')
    invoke(KUN,'bytecode',*flags,src,cvm,build=True)
    executables=[]
    for mode in ('on','off'):
        exe=d/(name+'-'+mode)
        invoke(KUN,'build','--b29','--opt-stats',*flags,src,exe,mode=mode,build=True)
        executables.append(exe)
    for data,expected,exitcode,error in rows:
        status,out,err=invoke(VM,cvm,data=data)
        assert status==exitcode and (expected is None or out==expected), (name,data,status,out,err)
        assert (error in err if error else not err), (name,data,err)
        if expected is None:
            assert len(out.splitlines())==24 and out.endswith(b'31\n44\n7\n'), out
        for exe in executables:
            actual=invoke(exe,data=data)
            assert actual==(status,out,err),(name,exe.name,data,(status,out,err),actual)


def success(name, program, result):
    verify(name,program,[(b'',result,0,None)])


def quoted(text):
    return json.dumps(text,ensure_ascii=False)


def repeated():
    # Numeric boundaries and a null value are distinct from a missing key.
    values=[('-0','0'),('0','0'),('-42','-42'),('128','128'),
            ('9223372036854775807','9223372036854775807'),
            ('-9223372036854775808','-9223372036854775808'),
            ('9223372036854775808','integer out of range'),
            ('-9223372036854775809','integer out of range'),
            ('123456789012345678901234567890','integer out of range'),
            ('1.25','invalid integer'),('-0.0','invalid integer'),
            ('1e3','invalid integer'),('3E-2','invalid integer'),
            ('null','expected JSON number'),('"123"','expected JSON number'),
            ('false','expected JSON number'),('{}','expected JSON number'),
            ('[]','expected JSON number')]
    srcs=[]
    answers=[]
    for i,(token,result) in enumerate(values):
        key = '鸟\\u0000列' if i%2 else '\\u9e1f\\u0000\\u5217'
        doc='{"'+key+'":[{"n":3},'+token+'],"🐔":7,"n":null}'
        srcs.append('    scan('+quoted(doc)+')')
        answers.extend([result,'7',result,'-1','true','expected JSON number','expected JSON number'])
    # The same syntactic producer must also cope with the slow representation
    # when the source crosses the 4096-byte native input cutoff.
    for length in (4096,4097):
        suffix='{"鸟\\u0000列":[0,82],"🐔":7,"n":null}'
        count=length-len(suffix.encode())
        srcs.append(f'    scan(string.concat(pad({count}),{quoted(suffix)}))')
        answers.extend(['82','7','82','-1','true','expected JSON number','expected JSON number'])
    text=r'''
fn pad(n:int) -> string {
    let a=array(byte,n)
    let j=0
    while j<n { a[j]=byte(32); j=j+1 }
    return freeze(a,n)
}
fn scan(src: string) {
    match json.parse(src) {
        Ok(doc) => {
            let a = json.get(doc,0,"鸟\0列")
            let v = json.at(doc,a,1)
            match json.int(doc,v) {
                Ok(x) => println(x)
                Err(e) => println(e)
            }
            match json.int(doc,json.get(doc,0,"🐔")) {
                Ok(x) => println(x)
                Err(e) => println(e)
            }
            match json.int(doc,json.at(doc,json.get(doc,0,"鸟\0列"),1)) {
                Ok(x) => println(x)
                Err(e) => println(e)
            }
            println(json.get(doc,0,"鸟"))
            println(json.get(doc,0,"n") != -1)
            match json.int(doc,json.get(doc,0,"n")) {
                Ok(x) => println(x)
                Err(e) => println(e)
            }
            match json.int(doc,json.get(doc,0,"missing")) {
                Ok(x) => println(x)
                Err(e) => println(e)
            }
        }
        Err(why) => { println(why); exit(8) }
    }
}
fn main() {
'''
    success('reads',text+'\n'.join(srcs)+'\n}',('\n'.join(answers)+'\n').encode())


NESTED=r'''
fn pair(first:string, second:string) {
    match json.parse(first) {
        Ok(a) => {
            let id = json.get(a,0,"id")
            match json.parse(second) {
                Ok(b) => {
                    match json.int(b,json.get(b,0,"id")) {
                        Ok(n) => println(n)
                        Err(reason) => println(reason)
                    }
                    match json.int(a,id) {
                        Ok(n) => println(n)
                        Err(reason) => println(reason)
                    }
                    match json.int(b,json.get(b,0,"id")) {
                        Ok(n) => println(n)
                        Err(reason) => println(reason)
                    }
                }
                Err(_) => println("bad second")
            }
            match json.int(a,json.get(a,0,"id")) {
                Ok(n) => println(n)
                Err(reason) => println(reason)
            }
        }
        Err(_) => println("bad first")
    }
}
fn main() {
    pair("{\"id\":51}","{\"p\":[1,2],\"id\":-78}")
    pair("{\"id\":98}","{\"x\":1,\"\\u0078\":2}")
    pair("{\"id\":1,}","{}")
}
'''

ESCAPE=r'''
fn parsed(source:string) -> json_doc {
    match json.parse(source) {
        Ok(doc) => return doc
        Err(e) => { println(e); exit(23) }
    }
}
fn show(doc: json_doc,key:string) {
    match json.int(doc,json.get(doc,0,key)) {
        Ok(v) => println(v)
        Err(why) => println(why)
    }
}
fn main() {
    let a=parsed("{\"a\":5}")
    let alias=a
    let b=parsed("{\"z\":44}")
    show(b,"z")
    show(alias,"a")
    let names=alias.keys
    names[1]="b"
    println(json.get(a,0,"a"))
    show(a,"b")
    alias.src="{\"a\":8}"
    show(a,"b")
    a.count=0
    println(json.get(alias,0,"b"))
    show(b,"z")
}
'''


# Access through a copied document reference. A field update must be visible
# even when later reads use the original binding rather than its alias.
ALIAS=r'''
fn main() {
    match json.parse("{\"id\":12}") {
        Ok(original) => {
            let q=original
            q.src="{\"id\":92}"
            match json.int(original,json.get(original,0,"id")) {
                Ok(n) => println(n)
                Err(e) => println(e)
            }
            q.count=0
            println(json.get(original,0,"id"))
        }
        Err(_) => exit(51)
    }
}
'''

# Two live Result values must not be backed by overwritable shared scratch.
SAVED=r'''
fn main() {
    match json.parse("[11,22]") {
        Ok(doc) => {
            let one=json.int(doc,json.at(doc,0,0))
            let two=json.int(doc,json.at(doc,0,1))
            let err=json.int(doc,-1)
            match two { Ok(n) => println(n)
                Err(_) => exit(11) }
            match one { Ok(n) => println(n)
                Err(_) => exit(12) }
            match err { Err(why) => println(why)
                Ok(_) => exit(13) }
        }
        Err(_) => exit(14)
    }
}
'''

OBSERVED=r'''
fn memory() {
    println(blocks()); println(cells()); println(arena()); println(peak())
    println(swept()); println(cycles()); println(autos())
}
fn main() {
    gcstep(3)
    match json.parse("{\"a\":31,\"other\":[0,1,2]}") {
        Ok(a) => {
            memory()
            match json.parse("{\"b\":44}") {
                Ok(b) => {
                    memory()
                    kfc()
                    memory()
                    match json.int(a, json.get(a,0,"a")) {
                        Ok(n) => println(n)
                        Err(_) => exit(42)
                    }
                    match json.int(b, json.get(b,0,"b")) {
                        Ok(n) => println(n)
                        Err(_) => exit(43)
                    }
                    println(7)
                }
                Err(_) => exit(41)
            }
        }
        Err(_) => exit(40)
    }
}
'''

FAULTS=r'''
fn main() {
    let key=read()
    let s="{\"x\":5}"
    if key==66u { s="{\"x\":null}" }
    if key==67u { s="{\"x\":1e}" }
    if key==68u { s="{\"x\":\"\\ud800\"}" }
    if key==69u { s="{\"x\":0}" }
    if key==70u {
        let b=array(byte,4)
        b[0]=byte(34)
        b[1]=byte(192)
        b[2]=byte(128)
        b[3]=byte(34)
        s=freeze(b,4)
    }
    println("before")
    match json.parse(s) {
        Ok(doc) => {
            match json.int(doc,json.get(doc,0,"x")) {
                Ok(n) => println(20/n)
                Err(why) => { println(why); exit(17) }
            }
        }
        Err(_) => exit(18)
    }
}
'''

with tempfile.TemporaryDirectory(prefix='json297-') as tmp:
    d=Path(tmp)
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
    env.update(KUN_CACHE_DIR=str(d/'cache'),KUN_NATIVE_BACKEND='register')
    repeated()
    success('nested',NESTED,b'-78\n51\n-78\n51\nbad second\n98\nbad first\n')
    success('escaped',ESCAPE,b'44\n5\n-1\n5\n8\n-1\n44\n')
    success('alias',ALIAS,b'92\n-1\n')
    success('saved',SAVED,b'22\n11\nexpected JSON number\n')
    success('observed',OBSERVED,None)
    for checked in (False,True):
        verify('errors'+str(checked),FAULTS,[
            (b'A',b'before\n4\n',0,None),
            (b'B',b'before\nexpected JSON number\n',17,None),
            (b'C',b'before\n',18,None),
            (b'D',b'before\n',18,None),
            (b'E',b'before\n',70,b'E0303'),
            (b'F',b'before\n',18,None)],checked)
print('PASS: repeated and nested JSON reads, escaped aliases, KFC counters, Unicode and NUL keys, integer boundaries, rejection and ordered diagnostics.')
