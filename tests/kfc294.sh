#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
t=$(mktemp -d)
trap 'rm -rf -- "$t"' EXIT
trap 'exit 1' HUP INT TERM
export KUN_CACHE_DIR="$t/cache"
unset KUN_REFERENCE KUN_GC_BACKEND KUN_B29_LINKED
python3 -I -B tools/kfc_abi.py --check
# A stale generated header and a stale literal must be detected and repaired.
mkdir -p "$t/tools" "$t/seed" "$t/view"
cp tools/kfc_abi.py "$t/tools/"
cp seed/kfc_abi.h seed/kfc_abi.inc "$t/seed/"
cp view/kfc-*.feed "$t/view/"
echo '/* stale */' >>"$t/seed/kfc_abi.h"
sed -i '/^# @kfc BITMAP$/{n;s/^LIT .*/LIT 0/;}' "$t/view/kfc-heap.feed"
if python3 -I -B "$t/tools/kfc_abi.py" --check 2>"$t/stale"; then exit 1; fi
grep -q 'kfc_abi.h' "$t/stale"
grep -q 'kfc-heap.feed' "$t/stale"
python3 -I -B "$t/tools/kfc_abi.py" --write
cmp "$t/seed/kfc_abi.h" seed/kfc_abi.h
cmp "$t/view/kfc-heap.feed" view/kfc-heap.feed
cc -std=c11 -O2 -Wall -Wextra -Werror tests/kfc294.c seed/kfc_heap.c seed/json24.c -o "$t/probe"
"$t/probe"

# Exercise both the dedicated slot in a current runtime and the actual
# generated fallback when the marker is absent or the revision is unknown.
cat > "$t/probe.kun" <<'KUN'
fn main() {
    let a = array(int, 3)
    a[2] = 127
    a = resize(a, 20)
    kfc()
    println(a[2])
    println(a[19])
}
KUN
bin/kun-front < "$t/probe.kun" > "$t/unit.chh"
bin/kun-high < "$t/unit.chh" > "$t/unit.feed"
cat view/aviary.feed >> "$t/unit.feed"
python3 -I -B - "$t" <<'PY'
from pathlib import Path
import re, subprocess, sys
sys.path.insert(0,str(Path.cwd()/"tools"))
import kfc_abi as K
d=Path(sys.argv[1])
template=Path("seed/egg-app").read_bytes()
assert template.count(K.MARKER)==1
for mode,marker in [("current", K.MARKER),("previous",b"KUN271_GC"),
                    ("unknown",K.MARKER[:-1]+b"?")]:
    image=template.replace(K.MARKER,marker.ljust(len(K.MARKER),b"\x00"))
    runtime=d/(mode+".runtime")
    runtime.write_bytes(image)
    cmd=[sys.executable,"-I","-B","tools/kun_native.py","--b29","--from-feed",
         runtime,d/"unit.feed","--kun",d/"unit.chh","--stats"]
    built=subprocess.run(cmd,capture_output=True,check=True,timeout=20)
    fast=mode=="current"
    stat=re.search(rb"\bgc_sites=([0-9]+)\b",built.stderr)
    assert stat and bool(int(stat.group(1)))==fast,(mode,built.stderr)
    asm=subprocess.run(cmd+["--assembly"],capture_output=True,check=True,timeout=20)
    assert (f"[r11+{K.KFC_OFFSET}]".encode() in asm.stdout)==fast
    exe=d/mode
    exe.write_bytes(built.stdout)
    exe.chmod(0o700)
    assert subprocess.check_output([exe],timeout=8)==b"127\n0\n"
print("PASS: KFC layout checks, dedicated dispatch slot and normal calls on missing or unknown revisions.")
PY
