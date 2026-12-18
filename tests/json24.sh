#!/bin/sh
# Compare the optimized parser against Kun's own diagnostic parser and use an
# independent JSON reader to check the native scanner's full output, not speed.
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
cat >"$tmp/json.kun" <<'KUN'
import std.json
fn verify(s: string, ok: bool) {
    if json.valid(s) != ok { exit(20) }
    match json.parse(s) {
        Ok(d) => {
            if !ok { exit(21) }
            match json.reference(s) {
                Err(reason) => { println(reason); exit(22) }
                Ok(ref) => {
                    if d.count != ref.count || d.src != ref.src { exit(23) }
                    let i = 0
                    while i < d.count {
                        if d.first[i] != ref.first[i] || d.last[i] != ref.last[i] { exit(24) }
                        if d.next[i] != ref.next[i] || d.kinds[i] != ref.kinds[i] { exit(25) }
                        if d.keys[i] != ref.keys[i] || d.values[i] != ref.values[i] { exit(26) }
                        i = i + 1
                    }
                }
            }
        }
        Err(e) => {
            if ok { println(e); exit(27) }
            match json.reference(s) {
                Ok(_) => exit(28)
                Err(detail) => { if detail != e { exit(29) } }
            }
        }
    }
}
fn integer(s: string, wanted: int, ok: bool) {
    match json.parse(s) {
        Err(_) => exit(30)
        Ok(d) => {
            match json.int(d,0) {
                Ok(n) => { if !ok || n != wanted { exit(31) } }
                Err(_) => { if ok { exit(32) } }
            }
        }
    }
}
fn main() {
    gcstep(1)
    verify("{\"\":\"\", \"\\u0000\": \"a\\u0000b\", \"n\": -0.50e+03}", true)
    verify("[{\"a\":[true,null,0]}, {\"a\":\"游隼\\ud83d\\udc14\"}]", true)
    verify("[\"\\u0000\",1.5,3E4,\"\\\\\",\"\\u00ff\"]",true)
    verify("{\"\\u0000\":1,\"\\u0000\":2}", false)
    verify("{\"鸟\":1,\"\\u9e1f\":2}",false)
    verify("\"\\ud801\"", false)
    verify("[null,]",false)
    verify("01",false)
    verify("1e-",false)
    verify("   ",false)
    verify("\"x\" trailing",false)
    integer("-999999999999999999",-999999999999999999,true)
    integer("-9223372036854775808",-9223372036854775808,true)
    integer("9223372036854775807",int(9223372036854775807u),true)
    integer("9223372036854775808",0,false)
    integer("-9223372036854775809",0,false)
    integer("1.0",0,false)
    integer("1e3",0,false)
    integer("-0",0,true)
    gcstep(0)
    let buf = array(byte,65536)
    let i = 0
    while i < len(buf) { buf[i]=byte(97); i=i+1 }
    buf[0]=byte(34)
    buf[254]=byte(34)
    verify(freeze(buf,255),true)
    buf[254]=byte(97)
    buf[255]=byte(34)
    verify(freeze(buf,256),true)
    buf[255]=byte(97)
    buf[65534]=byte(34)
    verify(freeze(buf,65535),true)
    buf[65534]=byte(97)
    buf[65535]=byte(34)
    verify(freeze(buf,65536),true)
    buf[1]=byte(192)
    verify(freeze(buf,65536),false)
    println("json24-ok")
}
KUN
bin/kun build --checked -O "$tmp/json.kun" "$tmp/json"
"$tmp/json" >"$tmp/elf"
grep -qx json24-ok "$tmp/elf"
bin/kun run -O "$tmp/json.kun" >"$tmp/vm"
cmp "$tmp/elf" "$tmp/vm"
cc -std=c11 -O2 -Wall -Wextra -Werror -fPIC -shared seed/json24.c seed/kfc_heap.c -o "$tmp/scan.so"
python3 -I -B - "$tmp/scan.so" <<'PY'
import ctypes as c, json, random, sys
class Result(c.Structure):
    _fields_=[('value', c.c_long), ('written', c.c_ulong)]
scan=c.CDLL(sys.argv[1]).kun_json
scan.argtypes=[c.c_uint, c.c_uint, c.c_void_p, c.c_ulong]
scan.restype=Result
def invoke(op, data, arg, cap):
    mem=c.create_string_buffer(cap + 32)
    mem[:len(data)]=data
    mem[cap:]=b'!'*32
    r=scan(op,arg,mem,cap)
    assert mem[cap:]==b'!'*32 and r.written<=cap
    return r.value,mem[:r.written]
def valid(data):
    def pairs(items):
        if len(dict(items))<len(items): raise ValueError
        return dict(items)
    def invalid(s): raise ValueError
    try:
        p=json.loads(data.decode('utf8'),object_pairs_hook=pairs,parse_constant=invalid)
        json.dumps(p,ensure_ascii=False).encode('utf8')
        return True
    except (UnicodeError,ValueError): return False
def check(data):
    good=valid(data)
    assert invoke(74,data,0,len(data))==(int(good),b''), data
    n,packed=invoke(73,data,len(data),min(65536,len(data)*7+16))
    if not good:
        assert n==0 and not packed
        return
    assert n>0
    p=0
    width=1 if len(data)<=255 else 2
    def get():
        nonlocal p
        p+=width
        return int.from_bytes(packed[p-width:p],'little')
    nodes=[]
    for _ in range(n):
        kind=packed[p]
        p+=1
        first,last,skip,a,b=(get() for _ in range(5))
        key=packed[p:p+a].decode()
        val=packed[p+a:p+a+b].decode()
        p+=a+b
        nodes.append((kind,first,last,skip,key,val))
    assert p==len(packed)
    def match(i,key,v):
        kind,first,last,skip,k,text=nodes[i]
        assert k==key and json.loads(data[first:last].decode())==v
        assert kind=={dict:1,list:2,str:3,int:4,float:4,bool:5,type(None):6}[type(v)]
        assert text==(v if type(v)==str else '')
        i+=1
        if type(v)==dict:
            for k,item in v.items():i=match(i,k,item)
        if type(v)==list:
            for item in v:i=match(i,'',item)
        assert skip==i
        return i
    assert match(0,'',json.loads(data.decode()))==n
rng=random.Random(2401)
def generate(depth):
    if depth==0 or rng.random()<0.55:
        return rng.choice([None,True,False,"🐔\x00🐤",'"\\\n',-23,7.5,11e-17,'','🙂',rng.randint(-10**18,10**18)])
    if rng.randrange(2):
        return {str(i)+'\x00鸟':generate(depth-1) for i in range(rng.randrange(5))}
    return [generate(depth-1) for _ in range(rng.randrange(5))]
for i in range(400):
    s=json.dumps(generate(5),ensure_ascii=(i%2==0)).encode()
    check(s)
    k=rng.randrange(len(s))
    check(s[:k])
    check(s[:k]+bytes([rng.randrange(256)])+s[k+1:])
for s in [b'"\\ud800"',b'"\\udfff"',b'{"z":1,"\\u007a":2}',b'"\xed\xa0\x80"',b'1.9e-',b'1\x00',b'"\\x00"',b'"\xf4\x90\x80\x80"']:
    check(s)
assert invoke(73,b'[]',3,2)==(-1,b'')
assert invoke(73,b'[]',2,2)==(-1,b'')
assert invoke(73,b'',0,65537)==(-1,b'')
PY
printf '%s\n' 'PASS: std.json compact index, Kun fallback/error parity, numeric and capacity boundaries, 1200 differential inputs, VM and native.'
