#!/bin/sh
# Check the final relocated CHV1 image, not a saved module metadata sidecar.
set -eu
cd "$(dirname "$0")/.."
root=$PWD
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
trap 'exit 1' HUP INT TERM
export KUN_CACHE_DIR="$work/cache" EGG_REGISTRY="$work/registry" KUN_NATIVE_BACKEND=register
unset KUN_GC_BACKEND KUN_ARRAY_BACKEND KUN_B29_LINKED KUN_B29_STREAM KUN_REFERENCE
kun=$root/bin/kun
egg=$root/bin/egg
cd "$work"
"$egg" new linked >log
cd linked
python3 -I -B - "$root" <<'PY'
from pathlib import Path
import sys
root = Path(sys.argv[1])
src = (root/'benchmarks/pi/pure/machin.kun').read_text()
fn, main = src.split('fn main()', 1)
Path('src/corepi.kun').write_text(fn.replace('fn arctan(', 'pub fn arctan('))
Path('src/main.kun').write_text('import local.corepi as calc\nfn main()'+main.replace('arctan(', 'calc.arctan('))
Path('expected').write_bytes((root/'benchmarks/pi/prefix.txt').read_bytes()[:10002])
PY
"$kun" build --b29 --opt-stats src/main.kun local 2>stats || { cat stats >&2; exit 1; }
grep -Eq 'stream_loops=[1-9]' stats
grep -Eq 'gc_sites=[1-9]' stats
grep -Eq 'linked_helpers=[1-9]' stats
./local >actual
cmp actual expected
KUN_B29_LINKED=off "$kun" build -O3 --opt-stats src/main.kun old 2>disabled
grep -Eq 'stream_loops=0( |$)' disabled
grep -Eq 'gc_sites=0( |$)' disabled
./old >actual
cmp actual expected
"$egg" build --b29 --verbose >log 2>cold
cp .egg/build/linked fresh
"$egg" build -O3 --locked --verbose >log 2>warm
test "$(grep -c '^cached ' warm)" = 2
cmp fresh .egg/build/linked
cmp fresh local
.egg/build/linked >actual
cmp actual expected
echo 'PASS: split integer loops, relocation and cold/warm Egg cache produce matching B-29 binaries and all 10000 decimals.'

"$kun" bytecode -O src/main.kun program.cvm
python3 -I -B - "$root" <<'PY'
from pathlib import Path
import os, sys
root=Path(sys.argv[1])
sys.path.insert(0,str(root/'tools'))
import b29_linked
from kun_native import read_program
runtime=(root/'seed/egg-app').read_bytes()
c=read_program(Path('program.cvm').read_bytes())
check=lambda x: b29_linked.identify(x,runtime)
h=check(c)
assert not b29_linked.identify(c,b'')
idx=sorted(i for i,k in h.items() if k=='hcl_index')
bases=sorted(i for i,k in h.items() if k=='gc_enter')
assert len(idx)==len(bases)==2
for at in [bases[1]+2,bases[1]+19,bases[1]+36, c[idx[1]+9][1]]:
    modified=c[:]
    modified[at]=(35,0)
    # Altering the second module cannot confer its privileges on another.
    assert not (set(range(bases[1],len(c))) & check(modified).keys())
    assert idx[0] in check(modified)
modified=c[:]
modified[idx[1]+9]=c[idx[0]+9]
assert idx[1] not in check(modified)
modified=c[:]
modified[next(i for i,x in enumerate(c) if x==(30,idx[0]))]=(30,idx[1])
assert not check(modified)
assert not check(c[:-1])
os.environ['KUN_GC_BACKEND']='reference'
assert not check(c)
PY
echo 'PASS: unknown KFC layouts, missing markers, altered checks and foreign helper targets retain ordinary calls.'

# The stream test exercises live references, changing inputs and first error
# positions. Keep it in another unit to force CHO1 relocation.
sed 's/^fn main() {/pub fn run_tests() {/' "$root/tests/b29-stream.kun" >src/streams.kun
printf 'import local.streams\nfn main() { streams.run_tests() }\n' >src/driver.kun
for mode in '' '--checked'; do
    "$kun" build --b29 --opt-stats --force $mode src/driver.kun app 2>stats || { cat stats >&2; exit 1; }
    grep -Eq 'stream_loops=[1-9]' stats
    "$kun" bytecode -O --force $mode src/driver.kun check.cvm
    for key in A B C D E F G H I J K L; do
        a=0; b=0
        printf %s "$key" | timeout 15 "$root/seed/egg-system" check.cvm >vm 2>vmerr || a=$?
        printf %s "$key" | timeout 15 ./app >actual 2>err || b=$?
        test "$a" = "$b" && test "$a" != 124 || exit 1
        cmp vm actual
        cmp vmerr err
        if [ "$key" = A ]; then grep -Fxq OK actual; fi
    done
done
echo 'PASS: linked multi-array operations, KFC counters and checked arithmetic diagnostics match VM.'
