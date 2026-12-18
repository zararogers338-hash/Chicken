#!/usr/bin/env python3
"""Check the native Kun Feed optimizer against the canonical toolchain.

Python is only the independent test harness. The optimizer, assembly passes
and --bootstrap children run with an explicit PATH containing no Python.
"""
from pathlib import Path
import os,random,re,shutil,struct,subprocess as sp,tempfile
ROOT=Path(__file__).resolve().parents[1]
BIN=ROOT/'bin'
PASSES=Path(os.environ.get('KUN_BOOTSTRAP_ROOT',BIN)).resolve()
TOOL=PASSES/'kun-feed-opt'
VM=ROOT/'seed/egg-system'
RNG=random.Random(300102)
SPECIAL=b'''LIT 9
STORE 50
#@ 12 8 work
READ
LIT 0
IADD
PRINT
LIT 20
#@ 12 13 work
LIT 22
IADD
PRINT
LOAD 50
LOAD 50
ADD
PRINT
LIT 50
GET
PRINT
LIT 0
JZ taken
LIT 99
PRINT
LABEL taken
CALL calc
PRINT
HALT 0
LABEL calc
LIT 2
LIT 7
MUL
RET
LABEL uncalled
LIT 123456789
PRINT
RET
'''
TRAPS=[
    'LIT 4\nLIT 0\nDIV', 'LIT 8\nLIT 0\nIMOD',
    'LIT 4294967295\nLIT 4294967295\nIMUL',
    'LIT 4294967295\nLIT 4294967295\nMUL\nLIT 0\nISUB\nLIT 0\nIDIV',
    'LIT 1\nLIT 0\nSUB\nLIT 0\nIMOD',
    'LIT 4194304\nGET','LIT 1\nITOF\nLIT 0\nITOF\nFDIV',
    'LIT 1\nSTORE 1\nLIT 0\nGET\nLIT 0\nDIV\nLIT 0\nMUL',
]
def main(d):
    path=d/'path'
    path.mkdir()
    for exe in ('sh','bash','dirname','basename','sed','cat','grep','awk','mktemp','rm','cp',
                'chmod','ln','cmp','mv','head','readlink','realpath','wc','as','objcopy','tr','env','cut'):
        source=shutil.which(exe)
        if source:(path/exe).symlink_to(source)
    assert not shutil.which('python3',path=str(path))
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
    env.update(PATH=str(path),KUN_BOOTSTRAP_ROOT=str(PASSES),KUN_CACHE_DIR=str(d/'cache'))
    def run(*command,data=b'',trace=False,check=True):
        p=sp.run(command,env=dict(env,KUN_PASS_TRACE='1' if trace else '0'),
                 input=data,cwd=ROOT,capture_output=True,timeout=90)
        if check:assert p.returncode==0,(command,p.returncode,p.stderr[-740:])
        return p
    def transform(src):
        p=run(TOOL,data=src,trace=True)
        assert p.stderr.count(b'Kun Feed opt:')==1,p.stderr[:320]
        stats={k:int(v) for k,v in re.findall(rb'(\w+)=(\d+)',p.stderr)}
        assert stats[b'before']>=stats[b'after']
        assert [x for x in src.splitlines() if x.startswith(b'#@')]==[x for x in p.stdout.splitlines() if x.startswith(b'#@')]
        return p.stdout,stats
    def execute(src,packet=b''):
        cvm=run(BIN/'kun-feed25',data=src).stdout
        (d/'test.cvm').write_bytes(cvm)
        r=run(VM,d/'test.cvm',data=packet,check=False)
        return r.returncode,r.stdout,r.stderr
    def equal(src,packet=b''):
        changed,stats=transform(src)
        before=execute(src,packet)
        after=execute(changed,packet)
        assert before==after,(src[:130],before,after)
        return changed,stats,before
    opt,stats,answer=equal(SPECIAL,b'\x0c')
    assert answer==(0,b'124218914',b''),answer
    assert all(stats[k]>0 for k in (b'folded',b'identity',b'direct',b'redundant',b'branches',b'unreachable')),stats
    assert b'LIT 42' in opt and b'LIT 123456789' not in opt
    assert run(TOOL,data=SPECIAL).stderr==b''
    for trap in TRAPS:
        _,_,answer=equal((trap+'\nHALT 0\n').encode())
        assert answer[0]!=0,trap
    # A similarly named callee is not an idempotent reset. Its effects stay.
    imposter=b'LIT 0\nCALL gc_reset\nCALL gc_reset\nJZ done\nLABEL done\nHALT 0\nLABEL gc_reset\nLIT 7\nPRINT\nRET\n'
    assert equal(imposter)[2][1]==b'77'
    # Labels are hard barriers even when there is only one predecessor.
    jumping=b'READ\nJZ right\nLIT 41\nJMP join\nLABEL right\nLIT 12\nLABEL join\nLIT 1\nIADD\nPRINT\n'
    for value in (0,1):equal(jumping,bytes([value]))
    # Same-frame repeated reads, then a store through an alias. Only the
    # uninterrupted second load may be replaced.
    read=b'LOAD 0\nLIT 1\nADD\nGET\n'
    probe=b'LIT 201\nSTORE 1\n'+read+read+b'ADD\nPRINT\nLIT 1\nLIT 88\nPUT\n'+read+b'PRINT\n'
    assert equal(probe)[2][1]==b'40288'
    # Real CHO1 signatures and heap marker are unreachable by design.
    for marker in (1262895922,1262895923,1262895924,1262895925,1128813652):
        metadata=f'JMP skip\nLIT {marker}\nLIT 1\nLIT 2\nLABEL skip\n'.encode()
        assert transform(metadata)[0]==metadata
    for malformed in (b'JMP absent\nLIT 1\nLIT 2\nADD\n',b'LIT 99999999999\n',b'BAD\n',b'LABEL d\nLABEL d\n'):
        assert transform(malformed)[0]==malformed
    # Seeded, independently generated alternatives. No unstructured writes.
    code=[]
    for i in range(300):
        a=RNG.randrange(0,100000);b=RNG.randrange(1,40000)
        op=RNG.choice('ADD SUB MUL DIV MOD EQ LT IADD ISUB IMUL IDIV IMOD ILT'.split())
        code.append(f'#@ {i+1} 3 fuzz\nLIT {i%2}\nJZ alt{i}\nLIT {a}\nLIT {b}\n{op}\nJMP use{i}\nLABEL alt{i}\nLIT {b}\nLIT {a}\nADD\nLABEL use{i}\nPRINT\nLIT 10\nWRITE\n')
    _,stats,answer=equal(''.join(code).encode())
    assert stats[b'branches']>=300 and stats[b'folded']>=300 and answer[0]==0
    print('PASS 300 control-flow cases, 8 fault paths, labels, aliases, metadata and malformed input')
    # Rebuild the pass using the installed no-Python compiler, then use the
    # new pass to optimize its own Feed. Independent assemblers must agree.
    units=[ROOT/'src'/n for n in ('kun-feed-opt.kun','kun-chn3.kun','kun-bind.kun','kun-ir.kun')]
    for src in units:
        app=d/src.stem
        built=run(BIN/'kun','build','--bootstrap',src,app,trace=True)
        assert b'Kun Feed opt:' in built.stderr,built.stderr[:320]
        hcl=run(BIN/'kun-front-core',data=src.read_bytes()).stdout
        raw=run(BIN/'kun-high',data=hcl).stdout+(ROOT/'view/aviary.feed').read_bytes()
        optimized,stats=transform(raw)
        assert stats[b'after']<stats[b'before']
        assert run(d/'kun-feed-opt',data=raw).stdout==optimized
        image=run(BIN/'kun-feed25',data=optimized).stdout
        glyphs=run(BIN/'chicken-feed',data=optimized).stdout
        assert run(BIN/'chickenc',data=glyphs).stdout==image
        if src==units[0]:
            (d/'self.cvm').write_bytes(image)
            assert run(VM,d/'self.cvm',data=raw).stdout==optimized
        print('PASS',src.name,stats[b'before'],'->',stats[b'after'])
    for checked in ([],['--checked']):
        for n,program in enumerate([
            'fn main(){let a=array(int,2);a[1]=41;println(a[1]+1)}',
            'fn main(){let x=int(read());println(42/x)}',
            'fn main(){let a=array(int,1);println(a[1])}',
            'fn main(){let x=9223372036854775807i;println(x+1)}',
            'fn main(){let x=0u;println(x-1u)}',
            'fn main(){let i=0;while i<1200 { let a=array(int,7);i=i+1 };kfc();println(blocks());println(cycles())}'
        ]):
            src=d/'input.kun';src.write_text(program+'\n')
            run(BIN/'kun','bytecode','--force',*checked,src,d/'base')
            run(BIN/'kun','build','--bootstrap','--force',*checked,src,d/'app')
            cases=[]
            for command in ((VM,d/'base'),(d/'app',)):
                p=run(*command,data=b'\0',check=False)
                cases.append((p.returncode,p.stdout,p.stderr))
            assert cases[0]==cases[1],(checked,n,cases)
    print('PASS canonical VM and bootstrap ELF agree on checked arithmetic, result, source diagnostics and GC')
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:main(Path(tmp))
