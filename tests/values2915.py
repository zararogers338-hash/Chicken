"""Compare guarded library calls to unmodified CHV1 with heap and fault checks."""
from pathlib import Path
import os,re,random,subprocess as sp,tempfile
root=Path(__file__).resolve().parents[1]
env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
def call(*args,packet=b'',**options):
    x=sp.run(args,env=dict(env,**options),cwd=work,capture_output=True,input=packet,timeout=75)
    return x.returncode,x.stdout,x.stderr
def check(src,packets,expected,stats=()):
    unit=work/'case.kun'
    unit.write_text(src)
    rc,_,err=call(root/'bin/kun','bytecode','--force',unit,work/'base')
    assert not rc,err[-500:]
    refs=[call(root/'seed/egg-system',work/'base',packet=x) for x in packets]
    for answer,s in zip(refs,expected):
        assert answer[0]==s,(answer[0],s,answer[1][-240:],answer[2][-240:])
    for enabled,gc in [('on','0'),('on','auto'),('off','auto')]:
        rc,_,err=call(root/'bin/kun','build','--force','--b29','--opt-stats',unit,work/'a',
                     KUN_B29_VALUES=enabled,KUN_KFC3=gc)
        assert rc==0,err[-490:]
        counts={key:int(n) for key,n in re.findall(rb'(\w+)=(\d+)',err)}
        for key in stats:
            assert (counts[key]>0)==(enabled=='on'),(key,enabled,counts[key])
        for i,packet in enumerate(packets):
            got=call(work/'a',packet=packet,KUN_REGEX_JIT='off' if gc=='0' else 'on')
            assert got==refs[i],(enabled,gc,packet,got[0],got[1][-200:],got[2][-180:],refs[i][1][-200:])
    return 3*len(packets)
def lit(s):
    return '"'+s.replace('\\','\\\\').replace('"','\\"').replace('\n','\\n').replace('\0','\\0')+'"'
rng=random.Random(150015)
numbers=['-0.0','0','-0','+00.005','1.0e-288','-1e288','-1e289','-9223372036854775808',
 '9223372036854775807','9223372036854775808','00000000000000000123456789012345678','0.1000000000000000001',
 '','-','e3','.','1.e+3','-12.3.45','1e+','1e-321','1e-0','1.E000000','+00123.400','1\0','1e000010']
for _ in range(60):
    numbers.append(str(rng.randrange(-10**17,10**17))+'e'+str(rng.randrange(-284,285)))
num="""import std.string
fn test(s:string) {
    match string.try_float(s) {
        Ok(x)=>println(float.bits(x))
        Err(problem)=>println(problem)
    }
    match string.try_int(s) {
        Ok(y)=>println(y)
        Err(other)=>println(other)
    }
}
fn main(){
"""+''.join(' test('+lit(x)+')\n' for x in numbers)+'}\n'
text="""import std.string
fn main(){
    let b=array(byte,1)
    b[0]=byte(int(read()))
    let s=freeze(b,1)
    println(string.valid(s))
    let base=string.concat("a鸡🐤","\\0字")
    let i=0
    let j=0
    while i<=5 {
        j=i
        while j<=5 {println(string.slice(base,i,j));j=j+1;}
        i=i+1
    }
    println(string.len(s))
    println(string.slice("x",0,int(read())))
}"""
json_src=r'''import std.json
fn main(){
    let s=" { \"x\" : -123.000015e-8 , \"s\": \"a \\\" b \\\\ \" , \"next\" : true, \"z\": -0, \"e\": 1e300 } "
    match json.parse(s){
        Ok(d)=>{
            println(json.stringify(d))
            let i=0
            while i<8 {
                match json.float(d,i) {
                    Ok(x)=>println(float.bits(x))
                    Err(why)=>println(why)
                }
                i=i+1
            }
        }
        Err(e)=>{println(e);exit(68)}
    }
}
'''
rx=r'''import std.regex
fn main(){
    let i=0
    while i<55 {
        if !regex.is_match("[AC]G|GG","aCGz") {exit(71)}
        if regex.fullmatch("[AC]G|GG","aCGz") {exit(72)}
        match regex.count("a|bc","aaabcbcx") {Ok(n)=>println(n) Err(e)=>println(e)}
        match regex.count("(?=.)","🐤a") {Ok(n)=>println(n) Err(e)=>println(e)}
        match regex.replace_all("([ab])","鸡a🐤b","[$1]") {Ok(n)=>println(n) Err(e)=>println(e)}
        match regex.capture("(a)?b","b",1) {Ok(n)=>println(n) Err(e)=>println(e)}
        match regex.find("A\x00C","GA\x00C") {Ok(n)=>println(n) Err(e)=>println(e)}
        match regex.replace_all("[","abc","d") {Ok(n)=>println(n) Err(e)=>println(e)}
        i=i+1
    }
}'''.replace('\\x00','\\0').replace(' Err(e)=>',', Err(e)=>')
observer=r'''import std.string
fn main(){
    let a="x鸡"
    println(string.concat(a,a))
    println(string.slice(a,0,1))
    println(cells())
    println(blocks())
    println(peak())
}'''
with tempfile.TemporaryDirectory() as tmp:
    work=Path(tmp)
    env.update(KUN_CACHE_DIR=str(work/'cache'),KUN_NATIVE_BACKEND='register')
    n=check(num,[b''],[0],[b'decimal_values'])
    n+=check(json_src,[b''],[0],[b'decimal_values'])
    n+=check(rx,[b''],[0],[b'rx_values'])
    n+=check(observer,[b''],[0])
    n+=check(text,[b'x\x01',b'v\x00',b'\xff\x01',b'b\x02'],[0,0,65,65],[b'text_values'])
    print('PASS:',n,'library/VM comparisons, 85 decimal inputs, JSON spans, Unicode, regex/JIT, observed heaps and exact errors.')
