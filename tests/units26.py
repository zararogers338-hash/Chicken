"""Compare the Linux one-shot compiler with the complete four-glyph pipeline."""
from pathlib import Path
import os
import subprocess as sp
import tempfile

root = Path(__file__).resolve().parents[1]
kun = root/"bin/kun"
unit = root/"bin/kun-unit"
environment = {k:v for k,v in os.environ.items() if not k.startswith(("KUN_","EGG_"))}
environment["KUN_NO_CACHE"]="1"

def call(*args,reference=False,expected=0):
    p=sp.run(args,cwd=d,env=dict(environment,KUN_REFERENCE=str(int(reference))),
             capture_output=True, stdin=sp.DEVNULL,timeout=45)
    assert p.returncode==expected,(args,p.returncode,p.stderr[:250])
    return p.stdout,p.stderr

with tempfile.TemporaryDirectory() as work:
    d=Path(work)
    for name in ["hello","arithmetic","records","documents"]:
        src=root/"benchmarks"/(name+".kun")
        for i,opts in enumerate([[],["--checked"]]):
            dest=d/f"字节码 {name} {i}.cvm"
            call(kun,"bytecode",*opts,src,dest)
            data=dest.read_bytes()
            raw=call(unit,*opts,src)[0]
            assert raw==data and data[:4]==b"CHV1",name
            call(kun,"bytecode","--force",*opts,src,dest,reference=True)
            assert data==dest.read_bytes(),name
    print("PASS: memory-based Kun compilation and ordinary/checked bytecode match the canonical four-glyph path.")
    entry=d/"用户程序.kun"
    entry.write_text('fn main() { println("🐔") }\n', encoding="utf8")
    out=d/"output with spaces"
    out.write_bytes(b"keep me")
    call(unit,"--publish",out,entry,expected=75)
    call(kun,"bytecode",entry,out,expected=73)
    assert out.read_bytes()==b"keep me"
    link=d/"out.link"
    link.symlink_to(out)
    call(unit,"--publish",link,entry,expected=75)
    assert link.is_symlink() and out.read_bytes()==b'keep me'
    call(kun,"bytecode",entry.name,"fresh.cvm")
    assert call(kun,"run","fresh.cvm")[0]=="🐔\n".encode()
    assert not list(d.glob(".kun-cvm-*"))
    for bad in ['fn main(){ println(unknown_value) }','fn main(){ let a: int = false }',
                'fn main(){ println("鸡"); nope() }']:
        entry.write_text(bad, encoding="utf8")
        assert call(unit,entry,expected=75)[0]==b''
        assert call(kun,"check",entry,expected=65)==call(kun,"check",entry,reference=True,expected=65)
    (d/"util.kun").write_text('pub fn twice(v: int)->int {return v*2}\n')
    entry.write_text('import local.util\nfn main(){ println(util.twice(21)) }\n')
    assert call(unit,entry,expected=75)[0]==b""
    assert call(kun,"run",entry)[0]==b"42\n"
    entry.write_text('fn main(){for v in [1,2]{println(v)}}\n')
    assert call(unit,entry,expected=75)[0]==b''
    assert call(kun,"run",entry)[0]==b"1\n2\n"
    print("PASS: UTF-8 paths, atomic publication, error parity and module/extended syntax fallback.")

