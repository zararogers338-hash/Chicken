"""CHN3 register selection and guest guard parity. All fixtures are local."""
from pathlib import Path
import tempfile,os,sys,hashlib,struct,re,subprocess as sp,random
p=Path(__file__).resolve().parents[1]
worker=p/'bin/kun-chn3'
env={k:v for k,v in os.environ.items() if not k.startswith(('KUN_','EGG_','CHICKEN_'))}
def invoke(*args,packet=b'',trace=False,success=True):
    proc=sp.run(args,capture_output=True,input=packet,cwd=w,timeout=90,
                env=dict(env,KUN_PASS_TRACE='1' if trace else '0'))
    if success:assert proc.returncode==0,(args,proc.returncode,proc.stderr[-300:])
    return proc
def encode(program):
    return b'CHV1'+b''.join(struct.pack('<BI',*i) for i in program)
lit=lambda x:(16,x)
def op(n):return n,0
def run(program,fault=False):
    packet=encode(program+[op(37)])
    (w/'result').write_bytes(packet)
    proc=invoke(p/'libexec/kun-chn3-link',p,worker.parent,w,trace=True)
    assert b'Kun CHN3 SSA blocks=' in proc.stderr
    expected=invoke(p/'seed/egg-system',w/'result',success=False)
    (w/'native').chmod(0o755)
    got=invoke(w/'native',success=False)
    assert got.returncode>=0 and (got.returncode!=0)==fault,(got.returncode,got.stderr[:250])
    assert (got.returncode,got.stdout,got.stderr)==(expected.returncode,expected.stdout,expected.stderr),(
        program[:30],got.returncode,expected.returncode,got.stdout[:100],expected.stdout[:100],got.stderr[:100],expected.stderr[:100])
    return (w/'blocks.s').read_text(),{k.decode():int(v) for k,v in re.findall(rb'(\w+)=(\d+)',proc.stderr)}
def fp(v):return [lit(v),op(76)]
with tempfile.TemporaryDirectory() as tmp:
    w=Path(tmp)
    # Two identical loads, reuse across a direct store, replacement with
    # an immediate and compare/JZ fusion. Never cross a branch target.
    program=[lit(5),(18,20),(17,20),op(34),lit(2),op(62),op(62),lit(10),op(67),(29,12),
             lit(99),op(36),lit(77),op(36)]
    asm,stats=run(program)
    assert stats['folded']>0 and stats['reused']>0
    for i in range(len(program)+1):assert f'.long .Lp{i}-.Lbase\n' in asm and f'.Lp{i}:\n' in asm
    asm,stats=run([(17,11),lit(12),op(67),(29,6),lit(91),op(36),lit(41),op(36)])
    assert stats['fused'] and 'jge .Lp6' in asm
    asm,stats=run([(17,34),lit(55),op(62),op(36)])
    assert stats['fused'] and re.search(r'add \w+,55\njo .Lvm80',asm)
    asm,stats=run([(17,1),lit(7),op(65),op(36)])
    assert stats['checks_elided'] and 'idiv rcx' in asm
    # Retaining six distinct loaded values must trigger a physical split.
    pressure=[]
    for _ in range(2):
        for j in range(7):pressure.extend([(17,123+j),op(35) if _==0 else (18,400+j)])
    asm,stats=run(pressure)
    assert stats['splits']>0
    print('PASS CHN3 SSA values, live range cuts, forwarded loads, immediate and branch selection')
    rng=random.Random(3101218)
    count=0
    for chunk in range(10):
        code=[]
        for k in range(128):
            dst=rng.randrange(12,25)
            a=rng.getrandbits(32)
            c=rng.getrandbits(32)
            # Exercise each stack shape. Interleave writes with live results
            # and make the right input die first on noncommutative arithmetic.
            code.extend([lit(a),(18,dst),(17,dst),op(34),lit(c),op(21),
                         (17,dst),op(61),(18,dst),(17,dst),op(rng.choice([21,22,23,26,27,61,67])),
                         lit(rng.randrange(2,900)),op(rng.choice([24,25,65,66])),
                         op(34),lit(k),op(62),op(22),op(36)])
            count+=1
        run(code)
    print('PASS',count,'randomized integer sequences with signed division, register reuse and stores')
    for k in range(4):
        code=[]
        for j in range(64):
            code+=fp(rng.randrange(100000))+fp(rng.randrange(1,400))+[op(rng.randrange(69,73)),op(34),op(74),op(36)]
        asm,stats=run(code)
        assert stats['checks_elided'] and 'ucomisd xmm0,xmm1' in asm
    # All comparisons should produce false except exact equality. Output
    # binary64 words directly so finite arithmetic cannot hide rounding.
    code=[]
    for _ in range(100):
        code+=fp(rng.randrange(1<<32))+fp(rng.randrange(1,10000))+[op(rng.randrange(69,75)),op(36)]
    run(code)
    # Addresses, aliasing, jumps, calls and structured tape boundaries.
    run([lit(777),lit(1234),op(20),lit(777),op(19),op(36)])
    run([lit(53),lit(53),(28,4),lit(19),op(22),op(36)])
    run([(30,5),lit(7),op(62),op(36),op(37),lit(7),lit(6),op(64),op(31)])
    run([op(6),op(7),lit(91),op(36),op(8),lit(3),op(36)])
    run([lit(1),lit(0),(29,5),lit(123),op(36),op(36)])
    print('PASS 356 finite FP samples and 5 control/memory cases')
    minus=[lit(0),lit(1),op(22)]
    minimum=[lit(2147483648),lit(2147483648),op(23),lit(2),op(23)]
    overflow=[lit(4294967295),lit(4294967295),op(64)]
    cases=[overflow+[op(35),op(35)],overflow+[lit(0),op(23)],minus+[op(69)],
           minus+fp(1)+[op(69)],fp(7)+fp(0)+[op(72)],minimum+minus+[op(65)],
           minimum+minus+[op(66)],minimum+[lit(1),op(63)],minimum+minimum+[op(62)],
           [lit(4194304),op(19)],[lit(4194304),lit(13),op(20)],
           [lit(1),lit(0),op(65),op(35),op(35)],[lit(9),lit(0),op(66)],
           [lit(1),lit(0),op(24)],[op(35)],[op(34)],[op(62)]]
    for case in cases:run([lit(323),op(36)]+case,True)
    for bad in (b'',b'CHV1',b'CHV1\x10',encode([(30,1)]),encode([(17,4194304)]),
                encode([op(7)]),encode([op(8)]),encode([(62,3)])):
        proc=invoke(worker,packet=bad,success=False)
        assert proc.returncode==65 and not proc.stdout
    print('PASS',len(cases),'original fault order, prefix and status comparisons, 8 malformed images')

