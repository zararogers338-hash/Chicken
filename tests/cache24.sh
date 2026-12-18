#!/bin/sh
# Every test path, including the compiler clone and caches, is private.
set -eu
cd "$(dirname "$0")/.."
python3 -I -B - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import shutil
import subprocess
import stat


def invoke(*args, log="", expected=b"42\n", status=0, data=b"", **overrides):
    env = dict(os.environ)
    for name in ("EGG_DRIVER_ROOT", "EGG_OBJECT_CACHE", "KUN_NO_CACHE", "KUN_CACHE_DIR", "KUN_CACHE_LOG"):
        env.pop(name, None)
    env.update(KUN_CACHE_DIR=str(cache), KUN_CACHE_LOG="1")
    env.update(overrides)
    if env["KUN_CACHE_DIR"] is None:
        del env["KUN_CACHE_DIR"]
    result = subprocess.run([kun, "run", *args], cwd=project, input=data, capture_output=True,
                            env=env, timeout=60)
    assert result.returncode == status and result.stdout == expected, (args, result)
    if log:
        assert result.stderr.startswith(("Kun cache: "+log).encode()), (args, result.stderr)
    return result.stderr


with TemporaryDirectory(prefix="kun-cache24-") as tmp:
    temp = Path(tmp)
    cache = temp / "cache storage"
    entries = cache / "run-v1"
    project = temp / "带 空格的项目"
    project.mkdir()
    kun = Path("bin/kun").absolute()
    f = project / "计算 1.kun"
    f.write_text("fn main(){println(42)}\n", encoding="utf8")
    invoke(f, log="MISS")
    obj, = entries.glob("*.cvm")
    assert stat.S_IMODE(entries.stat().st_mode) == 0o700
    assert stat.S_IMODE(obj.stat().st_mode) == 0o600
    assert obj.read_bytes().startswith(b"CHV1")
    before = obj.stat()
    invoke(f, log="HIT")
    assert obj.stat().st_ino == before.st_ino
    invoke(f, log="BYPASS", KUN_NO_CACHE="1")
    assert invoke(f, KUN_CACHE_LOG="0") == b""
    invoke("--checked", f, log="MISS")
    invoke("--checked", f, log="HIT")
    invoke("-O", f, log="MISS")
    invoke("--opt", f, log="HIT")
    invoke("-O", "--checked", f, log="MISS")
    invoke("--checked", "--opt", f, log="HIT")
    assert b"Kun opt:" in invoke("--opt-stats", f, log="BYPASS")
    invoke(f, "no-separator", log="BYPASS", expected=b"", status=64)
    assert len(list(entries.glob("*.cvm"))) == 4
    stamp = f.stat()
    f.write_text("fn main(){println(99)}\n", encoding="utf8")
    os.utime(f, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    invoke(f, log="MISS", expected=b"99\n")
    f.write_text("fn main(){println(42)}\n", encoding="utf8")
    # Even a changed, structurally valid CVM cannot run under the old hash.
    obj.write_bytes(b"CHV1\x25\x39\0\0\0")
    invoke(f, log="MISS")
    invoke(f, log="HIT")
    obj.with_suffix(".cvm.sum").write_bytes(b"x")
    invoke(f, log="MISS")
    print("PASS: single-file CVM cache hits, source content, option separation and damaged entries.")

    # The hit must re-run the VM and use current arguments and I/O.
    f.write_text('import std.os\nfn main() {\n    println(os.argc())\n'
                 '    println(read())\n    exit(7)\n}\n',encoding='utf8')
    invoke(f, "--", "a", log="MISS", data=b"A", expected=b"1\n65\n", status=7)
    invoke(f, "--", "", "x", log="HIT", data=b"B", expected=b"2\n66\n", status=7)
    f.write_text("fn main() {\n    println(1 / 0)\n}\n", encoding="utf8")
    first = invoke(f, expected=b"", status=70, log="MISS")
    assert b"E0303" in first and b":2:" in first
    same = project / "current.kun"
    same.write_bytes(f.read_bytes())
    second = invoke(same.name, expected=b"", status=70, log="HIT")
    plain = invoke(same.name, expected=b"", status=70, KUN_NO_CACHE="1", KUN_CACHE_LOG="0")
    assert b"current.kun:2:" in second and second.split(b"\n", 1)[1] == plain
    invalid = len(list(entries.glob("*.cvm")))
    f.write_text("fn main() {println(bad_name)}")
    assert b"E0101" in invoke(f, expected=b"", status=65, log="MISS")
    assert len(list(entries.glob("*.cvm"))) == invalid
    print("PASS: cached runs retain arguments, stdin, status, live diagnostics and failed compile isolation.")

    # Module dependency changes must always reach the normal project driver.
    f.write_text("import local.helper\nfn main() { println(helper.n()) }\n")
    lib = project / "helper.kun"
    lib.write_text("pub fn n()->int {return 42}\n")
    invoke(f, log="BYPASS")
    lib.write_text("pub fn n()->int {return 43}\n")
    invoke(f, log="BYPASS", expected=b"43\n")
    f.write_text("fn main(){println(42)}\n")
    insecure = temp/"shared"
    insecure.mkdir()
    insecure.chmod(0o777)
    invoke(f, log="BYPASS", KUN_CACHE_DIR=str(insecure))
    assert not list(insecure.iterdir())
    trap = temp/"link"
    trap.symlink_to(entries)
    invoke(f, log="BYPASS", KUN_CACHE_DIR=str(trap))
    invoke(f, log="MISS", KUN_CACHE_DIR=None, XDG_CACHE_HOME=str(temp/"xdg"))
    assert any((temp/"xdg/kun/run-v1").glob("*.cvm"))
    print("PASS: module bypass, isolated XDG fallback and rejection of unsafe cache locations.")

    # A parallel cold start must never publish a partial CVM or leave stages.
    f.write_text("fn main(){println(344)}\n")
    env = dict(os.environ, KUN_CACHE_DIR=str(cache), KUN_NO_CACHE="0", KUN_CACHE_LOG="0")
    env.pop("EGG_DRIVER_ROOT", None)
    jobs = [subprocess.Popen([kun, "run", f], cwd=project, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(4)]
    for job in jobs:
        out, err = job.communicate(timeout=60)
        assert job.returncode == 0 and out == b"344\n" and not err, (out, err)
    assert not list(entries.glob(".build-*"))
    invoke(f, log="HIT", expected=b"344\n")

    # Verify toolchain and imported installed-library identity in a copy.
    clone = temp / "clone"
    for folder in ["bin", "libexec", "seed", "tools", "view", "stdlib"]:
        shutil.copytree(folder, clone/folder)
    kun = clone / "bin/kun"
    f.write_text('import std.math\nfn main() { println(math.sqrt(9.0)) }\n')
    invoke(f, log="MISS", expected=b"3.0\n")
    invoke(f, log="HIT", expected=b"3.0\n")
    for name in ["bin/kun-front", "stdlib/hcl/math.body"]:
        resource = clone / name
        old = resource.stat()
        replacement = temp / "copy"
        shutil.copy2(resource, replacement)
        os.utime(replacement, ns=(old.st_atime_ns, old.st_mtime_ns))
        os.replace(replacement, resource)
        invoke(f, log="MISS", expected=b"3.0\n")
        invoke(f, log="HIT", expected=b"3.0\n")
    print("PASS: parallel cold starts, compiler and bundled-library replacement invalidate as expected.")
PY
