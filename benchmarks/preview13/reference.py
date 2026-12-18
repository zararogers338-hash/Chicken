"""Generate a protocol wrapper around the unaltered upstream init and computational kernels."""
from pathlib import Path
from hashlib import sha256
import csv, os, re, subprocess as sp, json, sys, math, struct, tempfile
BASE=Path(__file__).resolve().parent
SRC=BASE/'upstream'
UTIL=SRC/'utilities'
FILES={Path(s).stem:SRC/s.strip() for s in (UTIL/'benchmark_list').read_text().splitlines() if s.strip()}
DETAILS={r['kernel']:r for r in csv.DictReader((UTIL/'polybench.spec').read_text().splitlines(),delimiter='\t')}
assert len(FILES)==30 and set(FILES)==set(DETAILS)
def digest(data):
    return sha256(data).hexdigest()
def verify():
    for line in (BASE/'upstream.sha256').read_text().splitlines():
        h,k=line.split('  ')
        assert digest((SRC/k).read_bytes())==h,k

PRE=r'''
#include <inttypes.h>
#include <string.h>
#include <stdint.h>
#include <math.h>
static uint64_t h1,h2,count;
static void begin_digest(void) {
    h1=1469598103934665603ULL; h2=7809847782465536322ULL; count=0;
}
static void word(uint64_t x) {
#ifdef ORACLE
    if(fwrite(&x,sizeof x,1,stdout)!=1) exit(70);
#else
    h1=h1*1099511628211ULL+x;
    h2=h2*11400714819323198485ULL+x;
#endif
    count++;
}
static void observe(DATA_TYPE x) {
#ifdef DATA_TYPE_IS_INT
    word((uint64_t)(int64_t)x);
#else
    _Static_assert(sizeof(x)==8,"Expected a double");
    if(!isfinite(x)) exit(71);
    uint64_t bits;
    memcpy(&bits,&x,8);
    word(bits);
#endif
}
static void finish_digest(void) {
#ifdef ORACLE
    fprintf(stderr,"%" PRIu64 "\n",count);
#else
    printf("%" PRIu64 "\n%" PRIu64 "\n",h1,h2);
#endif
}
'''
def generated(name):
    s=FILES[name].read_text()
    i=s.index('static',s.index('/* DCE code.')) if '/* DCE code.' in s else s.rindex('static',0,s.index('void print_array'))
    s=s[:i]+PRE+s[i:]
    s=re.sub(r'POLYBENCH_DUMP_BEGIN\("[^"]+"\);','begin_digest();',s)
    s=re.sub(r'POLYBENCH_DUMP_END\("[^"]+"\);','finish_digest();',s)
    s=re.sub(r'POLYBENCH_DUMP_(?:START|FINISH);','',s)
    s=re.sub(r'fprintf\s*\(POLYBENCH_DUMP_TARGET,\s*DATA_PRINTF_MODIFIER,\s*([^;]+)\);',r'observe(\1);',s)
    s=re.sub(r'fprintf\s*\(POLYBENCH_DUMP_TARGET,\s*"\\n"\);','(void)0;',s)
    assert 'POLYBENCH_DUMP_TARGET' not in s and s.count('begin_digest();')==s.count('finish_digest();')>0,name
    start=s.index('init_array',s.index('int main'))
    s=s[:start]+'''#ifndef ORACLE
    setvbuf(stdout, NULL, _IONBF, 0);
    for (;;) {
        int code = getchar();
        if (code == EOF || code == 255) break;
        if (code != 1) return 60;
#endif
    '''+s[start:]
    s=s.replace('polybench_start_instruments;','''#ifndef ORACLE
    puts("1");
    if(getchar()!=2) return 61;
#endif''')
    s=s.replace('polybench_stop_instruments;','''#ifndef ORACLE
    puts("2");
    if(getchar()!=3) return 62;
#endif''').replace('polybench_print_instruments;','')
    s,n=re.subn(r'polybench_prevent_dce\((print_array\s*\(.*?\))\);',r'\1;\n#ifndef ORACLE\n    }\n#endif',s,flags=re.S)
    assert n==1,name
    return s

def build(name,d,oracle=False):
    case=FILES[name]
    src=d/(name+'-worker.c')
    src.write_text(generated(name))
    out=d/(name+('-oracle' if oracle else '-gcc'))
    cmd=['gcc','-std=gnu11','-ffp-contract=off','-DSMALL_DATASET','-I'+str(UTIL),'-I'+str(case.parent)]
    if name=='deriche':cmd.append('-DDATA_TYPE_IS_DOUBLE')
    cmd+=['-O0','-DORACLE'] if oracle else ['-O3','-march=native']
    sp.run(cmd+[str(src),str(UTIL/'polybench.c'),'-lm','-o',out],check=True,timeout=40)
    return out

def reference(name,d):
    exe=build(name,d,True)
    p=sp.run([exe],check=True,capture_output=True,timeout=30)
    lens=[int(v) for v in p.stderr.splitlines()]
    assert len(p.stdout)==8*sum(lens) and min(lens)>0
    integer=DETAILS[name]['datatype']=='int'
    values=struct.unpack('<'+('q' if integer else 'd')*sum(lens),p.stdout)
    assert all(math.isfinite(x) for x in values)
    idx=0
    hashes=[]
    for n in lens:
        h=1469598103934665603
        g=7809847782465536322
        for (x,) in struct.iter_unpack('<Q',p.stdout[8*idx:8*(idx+n)]):
            h=(h*1099511628211+x)%(1<<64)
            g=(g*11400714819323198485+x)%(1<<64)
        hashes.extend([str(h),str(g)])
        idx+=n
    (d/(name+'.raw')).write_bytes(p.stdout)
    rec=dict(size=lens,expected=hashes,oracle_sha256=digest(p.stdout),minimum=min(values),maximum=max(values))
    (d/(name+'.json')).write_text(json.dumps(rec))
    return rec
if __name__=='__main__':
    verify()
    out=Path(sys.argv[1]).resolve()
    out.mkdir(exist_ok=True)
    for k in FILES:
        print(k,reference(k,out)['size'],flush=True)
