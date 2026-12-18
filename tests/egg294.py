"""Gate Egg's link order, cache reuse and private execution snapshots."""
from pathlib import Path
import hashlib
import os
import selectors
import subprocess as sp
import tempfile
import time

egg = Path(__file__).resolve().parents[1] / "bin/egg"


def invoke(cwd, *args, status=0):
    p = sp.run([egg, *args], cwd=cwd, env=env, capture_output=True, timeout=30,
               stdin=sp.DEVNULL)
    assert p.returncode == status, (args, p.returncode, p.stdout, p.stderr)
    return p


def await_ready(p):
    deadline = time.monotonic() + 15
    with selectors.DefaultSelector() as sel:
        sel.register(p.stdout, selectors.EVENT_READ)
        while sel.select(max(0, deadline - time.monotonic())):
            line = p.stdout.readline()
            if line == b"ready\n":
                return
            if not line:
                raise AssertionError((p.poll(), p.stderr.read()))
    raise AssertionError("application did not reach the waiting state")


def during_execution(pkg, verb, resume, while_running):
    p = sp.Popen([egg, verb, "--locked", "--checked", "-O"], cwd=pkg, env=env,
                 stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE, bufsize=0)
    try:
        await_ready(p)
        # This nonblocking probe fails immediately if a guest still owns the lock.
        sp.run(["flock", "-n", ".egg", "true"], cwd=pkg, check=True, timeout=4)
        while_running()
        invoke(pkg, "check", "--locked")
        invoke(pkg, "build", "--locked")
        assert p.poll() is None
    finally:
        # Release the gate even on test failure.
        data = resume()
        out, err = p.communicate(input=data, timeout=15)
    assert not list((pkg/".egg").glob("command.*"))
    return p.returncode, out, err


def concurrency(base):
    invoke(base, "new", "gates")
    pkg = base/"gates"
    invoke(pkg,"install")
    entry = pkg/"src/main.kun"
    entry.write_text('fn main() { println("ready"); println(read()); exit(17) }\n')
    rc, out, err = during_execution(pkg, "run", lambda:b"A", lambda:None)
    assert (rc,out,err) == (17,b"65\n",b""), (rc,out,err)

    # A changed module must not move a fault onto the newly edited source.
    entry.write_text('import local.zed\nimport local.alpha\nfn main() {\n'
                     '    println("ready")\n    println(zed.value(int(read())) + alpha.value())\n}\n')
    (pkg/"src/alpha.kun").write_text("pub fn value() -> int { return 17 }\n")
    mod = pkg/"src/zed.kun"
    mod.write_text("pub fn value(x: int) -> int {\n    return x / 0\n}\n")
    invoke(pkg,"check","--checked","-O")
    def edit():
        mod.write_text("pub fn value(x: int) -> int { return x + 9 }\n")
    rc, out, err = during_execution(pkg, "run", lambda:b"B", edit)
    assert rc==70 and not out and b"zed.kun:2:14: Kun E0303" in err and b"return x / 0" in err, (rc,out,err)

    entry.write_text('fn main() { println(23) }\n')
    gate = pkg/"finish"
    (pkg/"tests/smoke.kun").write_text('''import std.fs
import std.os
fn main() {
    println("ready")
    while !fs.exists("finish") { os.sleep_ms(10) }
}
''')
    later = pkg/"tests/two.kun"
    later.write_text('fn main() { println("old") }\n')
    def mutate_test():
        later.write_text('fn main() { println("new"); exit(3) }\n')
    rc,out,err = during_execution(pkg, "test", gate.touch, mutate_test)
    assert rc==0 and b"old\n" in out and b"2 test file(s) passed" in out, (rc,out,err)
    assert b"FAIL tests/two.kun" in invoke(pkg,"test",status=1).stderr
    print("PASS: Egg run/test unlock before guest execution, preserve stdin, exit codes, source excerpts and test images.")


def reorder(base):
    invoke(base, "new", "--eggfile", "mods")
    pkg = base/"mods"
    nums = list(range(1,21))
    for i in nums:
        (pkg/f"src/lib{i}.kun").write_text(f"pub fn answer() -> int {{ return {i} }}\n")
    body = "fn main() {\n"+"".join(f"println(lib{i}.answer())\n" for i in nums)+"}\n"
    def build(order, expected):
        if order:
            (pkg/"src/main.kun").write_text("".join(f"import local.lib{i}\n" for i in order)+body)
        p = invoke(pkg, "build", "-O3", "--verbose")
        log = p.stderr.decode().splitlines()
        compiled = [Path(x[8:]).name for x in log if x.startswith("compile ")]
        cached = [Path(x[7:]).name for x in log if x.startswith("cached ")]
        assert set(compiled)==expected and len(compiled)+len(cached)==21, log
        assert sp.check_output([pkg/".egg/build/mods"],cwd=pkg,timeout=10)==b"".join(f"{n}\n".encode() for n in nums)
        records = (pkg/".egg/build/objects.tsv").read_text().splitlines()
        assert len(records)==21
        for item in records:
            digest,path,source = item.split("\t")
            assert path.startswith(".egg/cache/b29/") and (pkg/source).is_file()
            assert hashlib.sha256((pkg/path).read_bytes()).hexdigest()==digest
        return records[1:]
    original = build(nums, {p.name for p in (pkg/"src").glob("*.kun")})
    assert build(None, set())==original
    assert build(nums[::-1], {"main.kun"})==original
    print("PASS: Egg preserves all 20 library objects across reversed imports and rebuilds only main.")


with tempfile.TemporaryDirectory(prefix="egg294 ") as d:
    root = Path(d)
    env = dict(os.environ, EGG_REGISTRY=str(root/"reg"), KUN_CACHE_DIR=str(root/"cache"),
               KUN_NATIVE_BACKEND="register")
    concurrency(root)
    reorder(root)

