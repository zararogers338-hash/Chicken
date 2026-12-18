#!/bin/sh
# Local value numbering must preserve the first trap and all observable stores.
set -eu
cd "$(dirname "$0")/.."
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
trap 'exit 1' HUP INT TERM
export KUN_NATIVE_BACKEND=register KUN_CACHE_DIR="$d/cache"
cat >"$d/reuse.kun" <<'KUN'
fn energy(step: int) -> int {
    let total = 0
    let i = 0
    while i < 200000 {
        total = total + ((i * step + 3) % 71) * ((i * step + 3) % 71)
        i = i + 1
    }
    return total
}
fn main() {
    println(energy(41))
    let total = 0
    let i = 0
    let saved = 0
    while i < 4109 {
        saved = (i % 317) * (i % 317)
        total = total + ((i % 317) * (i % 317))
        i = i + 1
    }
    println(total + saved)
}
KUN
cat >"$d/trap.kun" <<'KUN'
fn main() {
    let i = int(9223372036854775806u)
    let n = 0
    let total = 0
    while n < 2 {
        total = total + ((i + 1) - (i + 1))
        i = i + 1
        n = n + 1
    }
    println(total)
}
KUN
for name in reuse trap; do
    bin/kun build --b29 --opt-stats "$d/$name.kun" "$d/$name" 2>"$d/stats" ||
        { cat "$d/stats" >&2; exit 1; }
    grep -Eq 'ssa_reused=[1-9]' "$d/stats"
    bin/kun bytecode -O "$d/$name.kun" "$d/$name.cvm"
    vm=0; rc=0
    timeout 10 seed/egg-system "$d/$name.cvm" >"$d/base" 2>"$d/base.err" || vm=$?
    timeout 10 "$d/$name" >"$d/out" 2>"$d/out.err" || rc=$?
    test "$vm" = "$rc"
    cmp "$d/base" "$d/out"
    cmp "$d/base.err" "$d/out.err"
    if [ "$name" = reuse ]; then
        test "$rc" = 0
        printf '329001467\n136321248\n' >"$d/gold"
        cmp "$d/gold" "$d/out"
    else
        test "$rc" = 70
        grep -q E0313 "$d/out.err"
    fi
done

python3 -I -B - <<'PY'
from pathlib import Path
import sys
sys.path.insert(0,str(Path('tools').resolve()))
import b29_ssa
from kun_native import Emitter

# Fresh definitions, commutation and loss of a live alias.
branch = [('read',1),('imm',11),('math',67),('exit',0)]
x = [('read',1),('imm',8),('math',62)]
y = [('imm',8),('read',1),('math',62)]
save = [('write',2)]
assert b29_ssa.number(branch+x+y+[('math',64)]+save).reused == 1
assert b29_ssa.number(branch+x+save+x+[('write',3)])[-2] == ('read',2)
for slot in (1,2):
    assert b29_ssa.number(branch+x+save+[('imm',5),('write',slot)]+y+save) is None
for other in (21,63,64,69):
    assert b29_ssa.number(branch+x+save+x[:2]+[('math',other)]+save) is None

# The original stack peak is five, even when the unrolled fast body fits in
# just three registers. Any extra entry into the middle rules out promotion.
def load(k):
    return [(17,0),(16,k),(21,0),(19,0)]
def store(k):
    return [(18,1),(17,0),(16,k),(21,0),(17,1),(20,0)]
expr = load(1)+load(2)+[(64,0)]
body = load(3)+expr+expr+[(64,0),(62,0)]+store(3)+load(1)+[(16,1),(62,0)]+store(1)
head = load(1)+[(16,11),(67,0)]
stop = len(head)+1+len(body)
code = head+[(29,stop+1)]+body+[(28,0),(37,0)]
for enabled,entry in ((False,False),(True,False),(True,True)):
    e = Emitter(code+([(28,9)] if entry else []),{})
    e.b29 = enabled
    asm = e.compile()
    assert e.stats["ssa_loops"] == int(enabled and not entry)
    if enabled and not entry:
        assert e.loop_pattern(0,stop)[2] == 5
        assert 'cmp r13,65531' in asm
    else:
        assert e.stats["ssa_reused"] == 0
PY
echo 'PASS: B-29 local SSA, single-evaluation traps, alias invalidation, pressure, original stack guards and branch barriers.'
