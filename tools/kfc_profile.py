#!/usr/bin/env python3
"""Build an isolated 24 MiB KFC toolchain, including its compiler and runtime."""
from pathlib import Path
from hashlib import sha256
import argparse
import os
import re
import shutil
import subprocess as sp
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PYTHON = [sys.executable, "-I", "-B"]


def feed_text(text):
    """The HCL emitter writes its unit header one ASCII byte at a time."""
    return "".join(f"LIT {b}\nWRITE\n" for b in text.encode("ascii"))


def configure(dest):
    abi = dest / "tools/kfc_abi.py"
    source = abi.read_text()
    if source.count("\nlarge_profile = False\n") != 1:
        raise RuntimeError("requires the standard KFC profile as input")
    abi.write_text(source.replace("\nlarge_profile = False\n", "\nlarge_profile = True\n"))
    # Recognized by both standard and large linkers, which reject mixtures.
    high = dest / "view/high.feed"
    pre, sep, rest = high.read_text().partition("LABEL top\n")
    old, new = (feed_text(f"LIT {marker}\n") for marker in (1262895922,1262895923))
    if not sep or not pre.endswith(old):
        raise RuntimeError("unrecognized HCL unit header")
    high.write_text(pre[:-len(old)] + new + sep + rest)


def build(dest, tmp):
    env = {k:v for k,v in os.environ.items()
           if not k.startswith(("EGG_", "KUN_", "CHICKEN_"))}
    env.update(TMPDIR=str(tmp), KUN_CACHE_DIR=str(tmp/"cache"),
               LC_ALL="C", PYTHONDONTWRITEBYTECODE="1")
    def run(*args, data=b"", quiet=False):
        return sp.run(args, cwd=dest, env=env, input=data, check=True,
                      stdout=sp.PIPE, stderr=sp.PIPE if quiet else None)
    run(*PYTHON, "tools/kfc_abi.py", "--write")
    run("sh", "rebuild-kfc.sh", "--write")
    run("sh", "build-system.sh", "--refresh")
    # Rebuild all HCL entry points, including the bytecode-only path. The
    # original, freestanding seed itself has always provided 4M VM cells.
    for name in ("high","high-debug","high-checked","link"):
        src = dest / "src" / (name+".ch")
        if name=="link":
            src.write_bytes(run("bin/chicken-feed", data=(dest/"view/link.feed").read_bytes()).stdout)
        text = src.read_bytes()
        if name.startswith("high-"):
            text += (dest/"src/high.ch").read_bytes()
        code = run("bin/chickenc", data=text).stdout
        exe = run("sh", "-c", "exec bin/chicken-pack 3<seed/egg", data=code).stdout
        target = dest/"bin"/("chicken-"+name)
        target.write_bytes(exe)
        target.chmod(0o755)
    run("sh","build-kun-locations.sh")
    run(*PYTHON,"tools/kfc_abi.py","--check")
    if (dest/"seed/egg").read_bytes() != (ROOT/"seed/egg").read_bytes():
        raise RuntimeError("bootstrap seed changed")
    probe = tmp/"heap.kun"
    probe.write_text("fn main() { let a=array(int,1000000); a[999999]=19; kfc(); println(a[999999]) }\n")
    built = run("bin/kun","build","--b29","--opt-stats",probe,tmp/"probe",quiet=True)
    if (not re.search(rb"\bgc_sites=[1-9]", built.stderr)
            or run(tmp/"probe").stdout != b"19\n"):
        raise RuntimeError("large-heap template or compiler digest verification failed")
    (dest/"KFC-PROFILE").write_text("KFC ABI 2 | 24 MiB | 3145728 cells | docs/heap2914.md\n")
    manifest = dest/"SHA256SUMS"
    with manifest.open("w") as out:
        for path in sorted(dest.rglob("*")):
            if path != manifest and path.is_file():
                print(sha256(path.read_bytes()).hexdigest(), " ./"+str(path.relative_to(dest)), file=out)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path,help="new installation outside the source tree")
    target=parser.parse_args().directory.expanduser().absolute()
    if target.exists() or target.is_symlink():
        parser.error("destination already exists")
    target=target.resolve()
    if target.is_relative_to(ROOT):
        parser.error("choose a sibling directory outside the source tree")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent,prefix=".kun-heap-") as temp:
        work=Path(temp)
        dest=work/"toolchain"
        # Standard C unit fixtures deliberately use buffers ending at the
        # V1 data limit, too small for V2's out-of-line bitmap. Keep those
        # tests in the original tree; its heap2914 suite adapts the buffers.
        ignore = shutil.ignore_patterns(".git",".egg","__pycache__","*.pyc")
        def exclude(path,names):
            return ignore(path,names) | ({"tests"} if Path(path)==ROOT else set())
        shutil.copytree(ROOT,dest,ignore=exclude)
        configure(dest)
        build(dest,work)
        if target.exists() or target.is_symlink():
            raise FileExistsError(target)
        dest.rename(target)
    print(f"Created 24 MiB KFC toolchain at {target}")


if __name__=="__main__":
    main()
