"""Portable CHV1 vs native intrinsics, bulk I/O and PCRE cache semantics."""
from pathlib import Path
import os, subprocess as sp,tempfile,random,re
p=Path(__file__).resolve().parents[1]
kun=p/'bin/kun'
env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
def run(*cmd,data=b'',**options):
    r=sp.run(cmd,cwd=d,input=data,env=dict(env,**options),capture_output=True,timeout=45)
    assert r.returncode==0,(cmd,r.returncode,r.stderr[-1000:])
    return r.stdout,r.stderr
def compare(program,buf,expected,keys):
    src=d/'check.kun'
    src.write_text(program)
    run(kun,'bytecode','--force',src,'test.cvm')
    assert run(p/'seed/egg-system','test.cvm',data=buf)[0]==expected
    for flag in ('on','off'):
        _,info=run(kun,'build','--b29','--force','--opt-stats',src,'test',KUN_B29_BUILTINS=flag)
        stats=dict(re.findall(rb'(\w+)=(\d+)',info))
        for key in keys:
            assert (int(stats[key])>0)==(flag=='on'),(key,info[-820:])
        got=run(d/'test',data=buf)[0]
        assert got==expected,(flag,len(got),got[:80],expected[:80])
with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp);env['KUN_CACHE_DIR']=str(d/'cc')
    rng=random.Random(2914)
    m=(1<<64)-1
    pairs=[(i,j) for i in [0,1,2,1<<63,m] for j in [0,1,63,64,65,m]]
    pairs+=[(rng.getrandbits(64),rng.getrandbits(64)) for _ in range(128)]
    source="""import std.bits
fn readword() -> uint {
    let z=0u
    let i=0
    while i<8 {z=z*256u+read();i=i+1;}
    return z
}
fn main(){
    let j=0
    while j<COUNT {
        let x=readword()
        let y=readword()
        println(bits.band(x,y))
        println(bits.bor(x,y))
        println(bits.bxor(x,y))
        println(bits.bnot(x))
        println(bits.shl(x,y))
        println(bits.shr(x,y))
        println(bits.rol(x,y))
        println(bits.ror(x,y))
        println(bits.popcount(x))
        println(bits.clz(x))
        println(bits.ctz(x))
        j=j+1
    }
}
""".replace('COUNT',str(len(pairs)))
    data=b''.join(i.to_bytes(8,'big') for row in pairs for i in row)
    values=[]
    for x,y in pairs:
        s=y%64
        values.extend([x&y,x|y,x^y,m^x,(x<<s)&m,x>>s,((x<<s)|(x>>(64-s)))&m,
            ((x>>s)|(x<<(64-s)))&m,x.bit_count(),64-x.bit_length(),(x&-x).bit_length()-1 if x else 64])
    compare(source,data,''.join(str(i)+'\n' for i in values).encode(),[b'native_bits'])
    print('PASS: 1738 bit results, CHV1 and B-29 (intrinsics on/off), zero, top bit and shifts modulo 64.')
    buf=bytes(rng.randrange(256) for _ in range(65536))
    src="""import std.buffer
fn main(){
    let a=array(byte,65536)
    if readn(0u,a)!=65536u {exit(64)}
    let b=buffer.pack(a)
    let alias=b
    if buffer.len(b)!=65536 || buffer.get(b,-1)!=-1 || buffer.set(b,65536,1) {exit(65)}
    if !buffer.set(alias,16383,247) || buffer.get(b,16383)!=247 {exit(66)}
    kfc()
    if buffer.write(b,1u)!=65536 {exit(67)}
    let t=buffer.make(17003)
    if !buffer.fill(t,125) || buffer.set(t,0,256) || buffer.copy(t,17002,a,2) {exit(68)}
    if buffer.write(t,1u)!=17003 {exit(69)}
    if buffer.len(buffer.make(-1))!=-1 || buffer.len(buffer.make(0))!=0 {exit(70)}
    print(freeze(a,65033))
}
"""
    output=buf[:16383]+bytes([247])+buf[16384:]+b'}'*17003+buf[:65033]
    compare(src,buf,output,[b'packed_buffers',b'text_blocks'])
    print('PASS: byteblock aliasing, 65536-byte stream, embedded NULs, invalid ranges, fill tails, collection and bulk output.')
    src="""import std.regex
fn main(){
    let i=0
    while i<33 {
        if !regex.is_match("a","ba") || regex.fullmatch("a","ba") {exit(71)}
        let b=array(byte,1)
        b[0]=byte(65+i)
        if i<26 && !regex.fullmatch(freeze(b,1),freeze(b,1)) {exit(72)}
        i=i+1
    }
    if regex.is_match("[","a") {exit(73)}
    if !regex.is_match("a\\0b","xa\\0b") {exit(74)}
    println(42)
}"""
    compare(src,b'',b'42\n',[b'regex_copies'])
    print('PASS: cached regex identity includes byte length, embedded NUL and full-match flags, eviction and invalid syntax.')
