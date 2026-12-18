#!/bin/sh
# Prove equal integer values only when the original arithmetic cannot trap.
set -eu
cd "$(dirname "$0")/.."
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
trap 'exit 1' HUP INT TERM
export KUN_NATIVE_BACKEND=register KUN_CACHE_DIR="$d/cache"
unset KUN_B29_EQUIV
cat >"$d/exact.kun" <<'KUN'
fn main() {
    let i = 0
    let total = 0
    while i < 12000 {
        total = total + (2 * i + 2) * (2 * (i + 1))
        i = i + 1
    }
    println(total)
    i = 1
    total = 0
    while i < 42 {
        let v = 7 * i + 7
        total = total + (i + 1) * 7
        i = i + 1
    }
    println(total)
}
KUN
cat >"$d/trap.kun" <<'KUN'
fn main() {
    let i = -9223372036854775808
    let total = 0
    while i < 2 {
        total = (i - i) + ((0 - i) + i)
        i = i + 1
    }
    println(total)
}
KUN
cat >"$d/risky.kun" <<'KUN'
fn f(x: int) -> int {
    let i = 0
    let total = 0
    while i < 10 {
        total = total + x - ((x + 1) - 1)
        i = i + 1
    }
    return total
}
fn main() {
    println(f(int(9223372036854775807u)))
}
KUN
for name in exact trap risky; do
    src="$d/$name.kun"
    bin/kun build -O3 --opt-stats "$src" "$d/$name" 2>"$d/trace" ||
        { cat "$d/trace" >&2; exit 1; }
    KUN_B29_EQUIV=off bin/kun build --b29 --opt-stats "$src" "$d/$name.off" 2>"$d/off" ||
        { cat "$d/off" >&2; exit 1; }
    grep -q 'value_loops=0 value_saved=0' "$d/off"
    bin/kun bytecode -O "$src" "$d/$name.cvm"
    vm=0
    timeout 6 seed/egg-system "$d/$name.cvm" >"$d/ref" 2>"$d/referr" || vm=$?
    for program in "$d/$name" "$d/$name.off"; do
        native=0
        timeout 6 "$program" >"$d/out" 2>"$d/err" || native=$?
        test "$native" = "$vm"
        cmp "$d/out" "$d/ref"
        cmp "$d/err" "$d/referr"
    done
    if [ "$name" = exact ]; then
        grep -Eq 'value_loops=[1-9][0-9]* value_saved=[1-9]' "$d/trace"
        test "$vm" = 0
        printf '2304288008000\n6314\n' >"$d/answer"
        cmp "$d/answer" "$d/ref"
    else
        if [ "$name" = trap ]; then grep -Eq 'value_loops=[1-9]' "$d/trace"; fi
        test "$vm" = 70
        grep -q E0313 "$d/referr"
    fi
done
python3 -I -B - <<'PY'
from pathlib import Path
import sys
sys.path.insert(0,str(Path("tools").resolve()))
import b29_value
head=[('read',1),('imm',8),('math',67),('exit',0)]
tail=[('read',1),('imm',1),('math',62),('write',1)]
a=[('read',1),('imm',2),('math',64),('imm',2),('math',62)]
b=[('read',1),('imm',1),('math',62),('imm',2),('math',64)]
body=a+[('write',2)]+b+[('write',3)]
assert b29_value.reduce(head+body+tail)[2] == 2
assert b29_value.reduce(head+body[:6]+[('imm',9),('write',2)]+body[6:]+tail) is None
for invalid in (('read',2),('imm',2)):
    assert b29_value.reduce(head[:1]+[invalid]+head[2:]+body+tail[:1]+[('imm',2)]+tail[2:]) is None
for op in [21,23,67,69]:
    assert b29_value.reduce(head+a+[('write',2)]+b[:-1]+[('math',op),('write',3)]+tail) is None
assert b29_value.reduce(head+[('read',2),('imm',1),('math',62),('imm',1),('math',63),('write',3)]+tail) is None
PY
echo 'PASS: B-29 proof-driven value numbering, live definitions, negative entry guard and original overflow behavior.'
