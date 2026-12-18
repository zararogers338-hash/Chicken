#!/bin/sh
# Compare the native launcher with the isolated compatibility path. All caches,
# compiler clones and user code in this test live in a disposable directory.
set -eu
cd "$(dirname "$0")/.."
python3 -I -B - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
from shutil import copytree
import os
import stat
import subprocess as sp

root = Path.cwd()
assert (root / "bin/kun-launch").is_file()
with TemporaryDirectory(prefix="kun-launch26-") as storage:
    test = Path(storage)
    project = test / "项目 26"
    project.mkdir()
    src = project / "空 参数.kun"
    src.write_text('import std.os\nfn main(){ match os.arg(0) { Ok(name) => println(name), Err(e) => println(e) }; println(read()); exit(6) }\n', encoding="utf-8")
    cache = test/"native cache"
    entries = cache/"run-v1"
    def invoke(*args, tool=root, expected=b"42\n", rc=0, log=None, data=b"", **env):
        options = {k:v for k,v in os.environ.items() if not k.startswith(("EGG_", "KUN_"))}
        options.update(KUN_CACHE_DIR=str(cache), KUN_CACHE_LOG="1")
        options.update(env)
        result = sp.run([tool/"bin/kun", "run", src, *args], cwd=project, input=data,
                        capture_output=True, env=options, timeout=40)
        assert (result.returncode,result.stdout)==(rc, expected), result
        if log:
            assert result.stderr.startswith(b"Kun cache: "+log),result
        return result.stderr
    invoke("--", "", log=b"MISS", data=b"X", expected=b"\n88\n", rc=6)
    invoke("--", "游隼", log=b"HIT", data=b"Z", expected="游隼\n90\n".encode(), rc=6)
    obj, = entries.glob("*.cvm")
    assert stat.S_IMODE(obj.stat().st_mode)==0o600
    assert (obj.with_suffix(".cvm.sum").read_bytes() ==
            sha256(obj.stem.encode()+obj.read_bytes()).hexdigest().encode()+b"\n")
    invoke("--", "K", KUN_REFERENCE="1", log=b"BYPASS", data=b"1", expected=b"K\n49\n", rc=6)
    invoke("--", "K", KUN_LAUNCHER="python", data=b"2", expected=b"K\n50\n", rc=6)
    invoke("--", "K", KUN_LAUNCHER="python", log=b"HIT", data=b"3", expected=b"K\n51\n", rc=6)
    print("PASS: single-file launcher retains input, user arguments, status, SHA-256 format and reference behavior.")
    src.write_text("fn main() { println(42) }\n",encoding="utf-8")
    private = test/"private"
    invoke(KUN_CACHE_DIR=str(private),log=b"MISS")
    cvm, = (private/"run-v1").glob("*.cvm")
    other = test/"unrelated"
    other.write_bytes(b"CHV1\x25\x01\0\0\0")
    cvm.unlink()
    cvm.symlink_to(other)
    invoke(KUN_CACHE_DIR=str(private),log=b"MISS")
    assert not cvm.is_symlink() and other.read_bytes()==b"CHV1\x25\x01\0\0\0"
    dup = test/"link"
    os.link(cvm,dup)
    invoke(KUN_CACHE_DIR=str(private),log=b"MISS")
    assert not cvm.samefile(dup)
    cvm.chmod(0o644)
    invoke(KUN_CACHE_DIR=str(private),log=b"MISS")
    assert stat.S_IMODE(cvm.stat().st_mode)==0o600
    print("PASS: untrusted permissions, symbolic links and hard-linked cache payloads force fresh compilation.")
    clone = test/"compiler copy"
    for directory in ["bin","seed","libexec","tools","stdlib","view"]:
        copytree(root/directory,clone/directory)
    invoke(tool=clone,log=b"MISS")
    invoke(tool=clone,log=b"HIT")
    unit=clone/"bin/kun-unit"
    if unit.exists():
        unit.rename(clone/"old-unit")
        invoke(tool=clone,log=b"MISS")
        invoke(tool=clone,log=b"HIT")
    (clone/"bin/kun-launch").rename(clone/"saved-launch")
    invoke(tool=clone,log=b"MISS")
    invoke(tool=clone,log=b"HIT")
    src.write_text("fn main() {\n    println(1/0)\n}\n",encoding="utf-8")
    for mode in ["native","python"]:
        report=invoke(KUN_LAUNCHER=mode,rc=70,expected=b"")
        assert b"E0303" in report and b":2:" in report
    print("PASS: compiler-helper changes invalidate the cache, compatibility fallback and error mapping agree.")
PY
