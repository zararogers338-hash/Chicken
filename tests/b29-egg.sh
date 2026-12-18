#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
egg=$root/bin/egg
d=$(mktemp -d)
trap 'rm -rf -- "$d"' EXIT
trap 'exit 1' HUP INT TERM
export EGG_REGISTRY="$d/registry" KUN_CACHE_DIR="$d/user-cache" KUN_NATIVE_BACKEND=register
mkdir "$d/with spaces"
cd "$d/with spaces"
"$egg" new --eggfile demo >"$d/log"
"$egg" new --lib kit >"$d/log"
cd demo
cat >src/lib.kun <<'KUN'
pub fn delta(x: int) -> int { return x + 1 }
KUN
cat >src/main.kun <<'KUN'
import local.lib as util
fn main() {
    let i = 0
    let total = 0
    while i < 10 {
        total = total + i
        i = i + 1
    }
    println(util.delta(total))
}
KUN

check_map() {
    local hash object source
    [[ $(wc -l <.egg/build/objects.tsv) == 2 ]]
    while IFS=$'\t' read -r hash object source; do
        [[ $object == "$1"* && -f $source && -f $object ]]
        [[ $(sha256sum <"$object" | cut -d' ' -f1) == "$hash" ]]
    done <.egg/build/objects.tsv
    [[ $(tail -c4 .egg/build/demo) == CHN3 ]]
    [[ $(.egg/build/demo) == 46 ]]
}
reject() {
    local rc=0
    "$egg" "$@" >"$d/log" 2>"$d/err" || rc=$?
    [[ $rc == 64 ]] && grep -q 'B-29' "$d/err"
}

"$egg" build -O >"$d/log"
check_map .egg/cache/
cp .egg/build/objects.tsv "$d/ordinary"
"$egg" build --locked -O3 --verbose >"$d/log" 2>"$d/first"
check_map .egg/cache/b29/
[[ $(grep -c '^compile ' "$d/first") == 2 ]]
grep -q 'B-29' "$d/first"
cp .egg/build/objects.tsv "$d/native"
cp .egg/build/demo "$d/binary"
"$egg" build --verbose --b29 --locked >"$d/log" 2>"$d/again"
[[ $(grep -c '^cached ' "$d/again") == 2 ]]
cmp "$d/native" .egg/build/objects.tsv
cmp "$d/binary" .egg/build/demo
"$egg" build --locked --opt-stats -O --b29 >"$d/log" 2>"$d/stats"
grep -q 'B-29 CHN3:' "$d/stats"
cmp "$d/binary" .egg/build/demo
"$egg" build --verbose -O --locked >"$d/log" 2>"$d/ordinary-again"
[[ $(grep -c '^cached ' "$d/ordinary-again") == 2 ]]
cmp "$d/ordinary" .egg/build/objects.tsv
"$egg" do ci --checked -O3 --locked >"$d/log" 2>"$d/task"
grep -q 'B-29' "$d/task"
check_map .egg/cache/b29/
reject run -O3
reject check --b29
reject build --cvm --b29
reject build -O3 --cvm
cp .egg/build/demo "$d/last"
cp .egg/build/objects.tsv "$d/last.tsv"
printf 'fn main() { println(missing) }\n' >src/main.kun
rc=0
"$egg" build --locked --b29 >"$d/out" 2>"$d/err" || rc=$?
[[ $rc == 65 ]]
cmp "$d/last" .egg/build/demo
cmp "$d/last.tsv" .egg/build/objects.tsv
cd ../kit
reject build --b29
cd ..
"$egg" new separate >"$d/log"
cd separate
"$egg" build --b29 >"$d/log" 2>"$d/default"
[[ $(.egg/build/separate) == 'Hello, Kun!' ]]
check_dir=.egg/cache/b29
mv "$check_dir" .egg/cache/saved
ln -s saved "$check_dir"
rc=0
"$egg" build --locked --b29 >"$d/log" 2>"$d/err" || rc=$?
[[ $rc == 73 ]]
[[ $(.egg/build/separate) == 'Hello, Kun!' ]]
echo 'PASS: Egg B-29 aliases, module graph, object cache isolation, task options, checked builds and failed publication.'
