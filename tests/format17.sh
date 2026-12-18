#!/bin/sh
# Run in an isolated temporary directory. Never update the shipped source.
set -eu
cd "$(dirname "$0")/.."
python3 -I -B -X utf8 - <<'PY'
from pathlib import Path
import os
import re
import stat
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path("tools").resolve()))
from kun_fmt import format_source


def invoke(*args, data=b"", status=0):
    r = subprocess.run(["bin/kun", *args], input=data, capture_output=True)
    if r.returncode != status:
        raise AssertionError((args, r.returncode, r.stdout[:150], r.stderr[:500]))
    return r.stdout


def lowered(src):
    # Discard source coordinates only. Preserve numeric user literals,
    # generated names, module visibility and all runtime instructions.
    hcl = subprocess.run(["bin/kun-front"], input=src.encode("utf-8"),
                         stdout=subprocess.PIPE, check=True).stdout
    hcl = re.sub(rb"(?m)^#[0-9]+:[0-9]+\n", b"", hcl)
    return re.sub(rb"(?m)^(@(?:import|ref) \S+ \S+|@export \S+) [0-9]+ [0-9]+",
                  rb"\1", hcl)


program = r'''# line
fn main(){let xs:List<int>=List<int>(); // empty
xs.push( - 2); /* before */let a=xs.get(0)- -3;
let b=(a+
1)*3
if (b<int(2.5)||b>=3&& !false){println("🐔 // \n\"#/*") }else{println(0)}
}'''
expected = r'''# line
fn main() {
    let xs: List<int> = List<int>(); // empty
    xs.push(-2); /* before */
    let a = xs.get(0) - -3;
    let b = (a +
        1) * 3
    if (b < int(2.5) || b >= 3 && !false) {
        println("🐔 // \n\"#/*")
    } else {
        println(0)
    }
}
'''
assert format_source(program) == expected
assert invoke("fmt", data=program.encode()) == expected.encode()
assert invoke("fmt", "-", data=expected.encode()) == expected.encode()
assert invoke("fmt", "--check", "-", data=program.encode(), status=1) == b"-\n"
assert format_source(program.replace("\n", "\r\n")) == expected.replace("\n", "\r\n")
assert format_source(" \t\n ") == ""
assert format_source("fn main(){}") == "fn main() {}\n"
assert "/*\n  }  { ,\n*/" in format_source("fn main(){/*\n  }  { ,\n*/println(42)}")
assert "identity<int>(2)" in format_source("identity < int > (2)")
template = """fn inc<T>(x:T)->T{return x+x}
fn main(){let a:Option<List<int>>=Some(List<int>())
match a{Some(v)=>{v.push(1);println(inc<int>(v.get(0)))},None=>println(-1)}}"""
assert "a: Option<List<int>> = Some(List<int>())" in format_source(template)
assert "Some(v) => {" in format_source(template)
assert "x < int(y)" in format_source("if x<int(y){}")
assert "i < n" in format_source("while i<n{i=i+1}")
assert "return -10" in format_source("return - 10")

for src in [program, template]:
    assert lowered(src) == lowered(format_source(src))
for folder in ("examples", "src", "stdlib/kun"):
    for path in sorted(Path(folder).rglob("*.kun")):
        before = path.read_bytes().decode("utf-8")
        after = format_source(before)
        assert format_source(after) == after, path
        assert lowered(before) == lowered(after), path

for invalid in (b"\xff", b"fn a(]", b"fn a(){", b"/*", b'"unterminated',
                b'"\\z"', b"\x00", b"1.", b"1u2", b'"' + b"a" * 257 + b'"',
                b" " * 131073, b";" * 32769, b"{" * 600 + b"}" * 600):
    assert invoke("fmt", data=invalid, status=65) == b""

with tempfile.TemporaryDirectory() as d:
    f, g = Path(d, "quoted 鸡.kun"), Path(d, "two.kun")
    f.write_bytes(program.encode())
    f.chmod(0o640)
    g.write_bytes(b"fn unfinished(){")
    assert invoke("fmt", f) == expected.encode()
    assert invoke("fmt", "--write", f, g, status=65) == b""
    assert f.read_bytes() == program.encode()
    assert g.read_bytes() == b"fn unfinished(){"
    g.write_bytes(template.encode())
    changed = (str(f) + "\n" + str(g) + "\n").encode()
    assert invoke("fmt", "--check", f, g, status=1) == changed
    assert f.read_bytes() == program.encode()
    original = invoke("run", f)
    assert invoke("fmt", "--write", f, g) == changed
    assert f.read_bytes() == expected.encode()
    assert invoke("run", f) == original
    assert invoke("run", g) == b"2\n"
    assert stat.S_IMODE(f.stat().st_mode) == 0o640
    unchanged = f.stat()
    assert invoke("fmt", "--check", f, g) == b""
    assert invoke("fmt", "--write", f) == b""
    assert os.path.samestat(unchanged, f.stat())
    link = Path(d, "link.kun")
    link.symlink_to(f)
    assert invoke("fmt", "--write", link, status=66) == b""
    assert link.is_symlink()
    assert invoke("fmt", "--write", "-", status=64) == b""
    assert invoke("fmt", "--write", "bad.chh", status=64) == b""
    assert not list(Path(d).glob(".kun-fmt-*"))
    assert invoke("format", g) != g.read_bytes()
print("PASS: kun fmt, idempotence, lexical safety, atomic writes, unchanged Kun lowering and runtime output.")
PY
