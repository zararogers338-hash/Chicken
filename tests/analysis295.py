"""Positive compiler path checks plus counterexamples to weaker guards."""
import json, os, re, subprocess, sys, tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'tools'))
import b29_memory as mem
from b29_memory import Memory

# A load value can be reused only as long as its local SSA name remains
# live, with no intervening heap write through any receiver.
read = ('at',(1,1))
val = ('var',3)
for barrier in [('set',3,('imm',9)),('put',2,('imm',2)),('label',8,('imm',0))]:
    m=Memory({})
    assert m.forward([('set',3,read),barrier,('set',5,read)])[-1][-1]==read
m=Memory({})
assert m.forward([('set',3,read),('set',5,read)])[-1][-1]==val and m.reused==1
assert mem.displacement(('add',('imm',7),('var',1)),1)==7
for bad in [('uadd',('var',1),('imm',1)),('sub',('var',1),('imm',65536))]:
    try:
        mem.displacement(bad,1)
    except ValueError:
        continue
    raise AssertionError(bad)

def build(path,tag,expected,**flags):
    app=d/tag
    env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
    env.update(KUN_B29_EXPLAIN="1",KUN_CACHE_DIR=str(d/'cache'),**flags)
    p=subprocess.run([root/'bin/kun','build','--b29','--opt-stats',path,app],
                     cwd=d,env=env,capture_output=True,text=True,timeout=20)
    assert not p.returncode,p.stderr
    assert subprocess.check_output([app],timeout=5)==expected,tag
    plans=[json.loads(x[8:]) for x in p.stderr.splitlines() if x.startswith('B-29 IR ')]
    stats={k:int(n) for k,n in re.findall(r"(\w+)=(\d+)(?=\s|$)",p.stderr)}
    return plans,stats

with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp)
    peak=root/'benchmarks/preview4/peaks.kun'
    plans,stats=build(peak,'fast',b'88881\n')
    assert stats['window_loops']==1 and stats['predicated_updates']==1
    assert any(x.get("windows")=={"1":[0,2]} and x["trim"]==2 for x in plans)
    _,stats=build(peak,'slow',b'88881\n',KUN_B29_WINDOWS='off')
    assert not stats['window_loops']
    # Keep the final guard even when the second receiver has negative offsets.
    # For the first call, b[4] is valid but i == 5 must exit without reading it.
    lib=d/'ragged.kun'
    lib.write_text('''pub fn total(a: ints,b: ints) {
    let i = 1
    let s = 0
    while i < len(a) && i < len(b) {
        let v = a[i]
        s = s + v + b[i - 1]
        i = i + 1
    }
    println(i)
    println(s)
}''')
    main=d/'main.kun'
    main.write_text('''import local.ragged
fn main() {
    let a = array(int,6)
    let b = array(int,5)
    b[4]=12
    ragged.total(a,b)
    ragged.total(b,a)
    ragged.total(a,a)
}''')
    expected=b'5\n0\n5\n12\n6\n0\n'
    plans,stats=build(main,'linked',expected)
    assert stats['window_loops']==1 and stats['linked_helpers']>0,stats
    _,stats=build(main,'unlinked',expected,KUN_B29_LINKED="off")
    assert stats['window_loops']==0
    # Reload through an alias after writing b[i+1]. A forwarded store to b
    # may feed the next b load, but must not replace a load through a.
    f=d/'alias.kun'
    f.write_text('''fn copy(a: ints,b: ints) {
    let i=0
    let s=0
    while i < len(a)-1 {
        let v=a[i+1]
        s=s+a[i+1]
        b[i+1]=v+1
        s=s+a[i+1]
        i=i+1
    }
    println(s)
}
fn main(){
    let a=array(int,10)
    let b=array(int,10)
    copy(a,b)
    copy(a,a)
}''')
    plans,stats=build(f,'alias',b'0\n9\n')
    assert stats['memory_versions']>=2 and stats['forwarded_loads']>=1,stats
    _,stats=build(f,'reload',b'0\n9\n',KUN_B29_MEMORY="off")
    assert not stats['forwarded_loads']
print('PASS: verified window plans, checked displacement, optional passes, independently guarded lengths and memory invalidation.')
