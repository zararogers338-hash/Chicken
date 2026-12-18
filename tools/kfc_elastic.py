"""Build Kun's elastic KFC image from the checked, fixed HCL collector.

Only the bump limit in kh_grow changes: KFC first checks its bins, then
collects once, then tries the coalesced free lists before asking for growth.
The CHV1 helper is executable even in an unmodified freestanding seed.
"""
from pathlib import Path
import re
import subprocess as sp
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import kfc_abi as K
from kfc_profile import feed_text


def capacity():
    # Slot 48 is precisely the allocation's "already collected" bit. Slot 62
    # is temporary bin-lookup scratch, dead when the bump path is taken.
    # Leave the proposed frontier below the result on the operand stack.
    code = f"""
LABEL kx_bound
LOAD {K.CAPACITY}
DUP
JZ kx_initial
JMP kx_current
LABEL kx_initial
DROP
LIT 1048576
LABEL kx_current
STORE 62
LOAD 48
JZ kx_return
LOAD {K.FIXED}
JZ kx_probe
JMP kx_return
LABEL kx_probe
LOAD 2
LOAD 47
ADD
LOAD 62
LT
JZ kx_check_8
JMP kx_return
LABEL kx_return
LOAD 62
RET
"""
    # Keep the two 64-bit class masks. Spans beyond the last class
    # share its ordered lookup, with exact span checks before splitting.
    code+="""
LABEL kx_span
DUP
LIT 4194304
LT
JZ kx_last_bin
JMP kx_divisor
LABEL kx_last_bin
DROP
LIT 4194303
LABEL kx_divisor
LIT 16
RET
"""
    tiers=(8,16,24,32,64,128,256)
    for i,n in enumerate(tiers):
        next_label=f"kx_check_{tiers[i+1]}" if i+1<len(tiers) else "kx_return"
        if n==32:
            # Only a compatible system VM can provide the high bitmap.
            code+=f"""LABEL kx_check_32
LOAD {K.WIDE_OFFSET}
JZ kx_return
LOAD {K.COMPAT}
JZ kx_32
JMP kx_return
"""
        entry="kx_32" if n==32 else f"kx_check_{n}"
        end=K.EMPTY_STRING+n*131072
        assert end<=K.HEAP_END
        code+=f"""LABEL {entry}
LOAD 2
LOAD 47
ADD
LIT {end}
LT
JZ {next_label}
LIT {end}
STORE {K.CAPACITY}
LOAD {K.TRACE_HEAP}
JZ kx_grew_{n}
"""
        for c in f"KFC heap grow capacity_mib={n}\n".encode():
            code+=f"LIT {c}\nERR\n"
        code+=f"LABEL kx_grew_{n}\nLIT {end}\nRET\n"
    return code


def generate():
    original=(ROOT/'view/high.feed').read_text()
    if K.large_profile:
        return original
    pre,sep,rest=original.partition("LABEL top\n")
    magic=feed_text("LIT 1262895922\n")
    if not sep or not pre.endswith(magic):
        raise ValueError("unknown HCL unit marker")
    pre=pre[:-len(magic)] + feed_text(f"LIT {K.UNIT_MAGIC}\n")
    main,sep,_=rest.partition('# BEGIN generated KFC image\n')
    if not sep:
        raise ValueError("missing KFC image")
    def read(part):
        src=(ROOT/f'view/kfc-{part}.feed').read_text()
        def field(m):
            symbol,op=m.groups()
            return f'# @kfc {symbol}\n{op} {getattr(K,symbol)}'
        return re.sub(r'^# @kfc (\w+)\n(LIT|LOAD|STORE) \d+$',field,src,flags=re.M)
    heap=read('heap')
    limit=f'# @kfc HEAP_END\nLIT {K.HEAP_END}\n'
    if heap.count(limit)!=1:raise ValueError("unknown bump check")
    heap=heap.replace(limit,'CALL kx_bound\n')+capacity()
    bitmap=f'# @kfc BITMAP\nLIT {K.BITMAP}\n'
    coarse='LABEL kh_coarse\nLIT 16\nDIV\n'
    if heap.count(bitmap)!=1 or heap.count(coarse)!=1:
        raise ValueError("unknown KFC bitmap or size-class operation")
    heap=heap.replace(bitmap,f'LIT 3670016\nLOAD {K.WIDE_OFFSET}\nADD\n')
    heap=heap.replace(coarse,'LABEL kh_coarse\nCALL kx_span\nDIV\n')
    source=(read('roots')+heap+read('mark')).encode()
    embed=sp.check_output([ROOT/'bin/chickenc'],input=(ROOT/'src/kfc-embed.ch').read_bytes())
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as d:
        program=Path(d)/'embed.cvm'
        program.write_bytes(embed)
        image=sp.check_output([ROOT/'seed/egg',program],input=source).decode()
    return pre+"LABEL top\n"+main+sep+"LABEL kfc_image\n"+image+"RET\n# END generated KFC image\n"


if __name__=='__main__':
    sys.stdout.write(generate())
