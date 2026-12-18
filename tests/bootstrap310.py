"""Automatic no-Python route and integration of native passes."""
from pathlib import Path
import tempfile,os,shutil,sys,subprocess as sp
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'tools'))
from kun_opt import parse, ParsedFeed
env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','CHICKEN_','EGG_'))}
feed=ParsedFeed('LABEL entry\nLIT 1\nSTORE 1\nHALT 0\n')
a=parse(feed);b=parse(feed)
a[0].labels.append('other');a[0].code.clear()
assert len(b[0].code)==3 and parse(feed)==b and b[0].labels==['entry']
with tempfile.TemporaryDirectory() as td:
    d=Path(td);path=d/'host';path.mkdir()
    for tool in 'ln cat wc chmod grep sh mv rm as objcopy sed mktemp dirname mkdir awk cmp cp'.split():
        (path/tool).symlink_to(shutil.which(tool))
    def build(name,opts,source,expected=0,**settings):
        e=dict(env,**settings)
        p=sp.run([root/'bin/kun','build','--force',*opts,source,d/name],env=e,cwd=d,
                 capture_output=True,timeout=100)
        assert p.returncode==expected,(name,p.returncode,p.stderr[-430:])
        return p.stderr
    src=root/'examples/egraph.kun'
    trace=build('portable',['--b29','--opt-stats'],src,PATH=str(path))
    assert b'Kun CHN3 SSA' in trace and b'no Python' in trace
    build('forced',['--b29'],src,KUN_B29_BACKEND='native')
    build('standalone',['--bootstrap'],src)
    assert len({(d/n).read_bytes() for n in ['portable','forced','standalone']})==1
    build('nohost',['--b29'],src,69,PATH=str(path),KUN_B29_BACKEND='extended')
    build('bad',['--b29'],src,64,KUN_B29_BACKEND='invalid')
    assert not (d/'nohost').exists() and not (d/'bad').exists()
    log=build('extended',['--b29','--opt-stats'],src,KUN_PASS_TRACE='1',KUN_NATIVE_PASSES='required')
    assert all(b in log for b in (b'Graph.live native',b'Flow.decode native',b'Kun pass ssa engine=kun',b'Kun pass egraph engine=kun'))
    build('reference',['--b29'],src,KUN_NATIVE_PASSES='off',KUN_FEED_SNAPSHOT='off',KUN_INLINE_SROA='0')
    assert (d/'reference').read_bytes()==(d/'extended').read_bytes()
    oracle=sum((i+7)*8 for i in range(100000))
    for item in ['portable','extended','reference']:
        assert sp.check_output([d/item],timeout=30)==f'{oracle}\n'.encode()
    print('PASS no Python route, numeric output, SSA, type transfer, equivalence, snapshot isolation and forced failure')
