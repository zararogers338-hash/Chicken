#!/usr/bin/env bash
# Eggfile integration. Keep every project, registry and output under one sandbox.
set -euo pipefail
export LC_ALL=C
unset CDPATH
egg=$(cd -P -- "$(dirname -- "$0")/.." && pwd)/bin/egg
tmp=$(mktemp -d /tmp/eggfile.XXXXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 130' INT
trap 'exit 143' HUP TERM
export EGG_REGISTRY="$tmp/private registry"
mkdir "$tmp/work space"
cd "$tmp/work space"
fail() { printf 'FAIL: Eggfile: %s\n' "$*" >&2; exit 1; }
reject() {
    if "$egg" "$@" >"$tmp/out" 2>"$tmp/err"; then fail "egg $* unexpectedly succeeded"; fi
    [[ -s $tmp/err ]] || fail "egg $* gave no diagnostic"
}
snapshot() {
    find . -printf '%y %p\n' | sort
    find . -type f -print0 | sort -z | xargs -0 sha256sum
}
comments() {
    for marker in '# keep header' '// keep version' '/* keep block'; do
        grep -Fq "$marker" Eggfile || fail "lost $marker"
    done
    grep -Fq 'task ci' Eggfile || fail 'lost task'
    [[ ! -e Egg.toml ]] || fail 'edit left a second manifest'
}

"$egg" new --eggfile --lib calc >/dev/null
"$egg" new --eggfile demo >/dev/null
for name in calc demo; do
    [[ -f $name/Eggfile && ! -e $name/Egg.toml && -f $name/tests/smoke.kun ]] || fail "layout $name"
done
[[ -f calc/src/lib.kun && -f demo/src/main.kun ]] || fail 'missing starter source'

(
    cd calc
    printf 'lib "calc" {}\n' >Eggfile
    "$egg" plan >"$tmp/default"
    grep -Fq '0.1.0' "$tmp/default"
    # A package's own CI must never be invoked by pack, publish or install.
    printf 'lib "calc" { task ci { test } }\n' >Eggfile
    printf 'fn main() { create("%s/dependency-ran"); exit(91) }\n' "$tmp" >tests/smoke.kun
    "$egg" export >"$tmp/canonical"
    grep -Fxq '[package]' "$tmp/canonical"
    grep -Fxq '[dependencies]' "$tmp/canonical"
    if grep -q 'task' "$tmp/canonical"; then fail 'task in exported manifest'; fi
    "$egg" pack "$tmp/calc.egg" >/dev/null
    "$egg" unpack "$tmp/calc.egg" "$tmp/unpacked" >/dev/null
    cmp "$tmp/canonical" "$tmp/unpacked/Egg.toml"
    [[ ! -e $tmp/unpacked/Eggfile && ! -e Egg.toml ]] || fail 'two package manifests'
    "$egg" publish "$tmp/calc.egg" >/dev/null
)

cd demo
cat >src/main.kun <<'KUN'
import calc
fn identity<T>(value: T) -> T { return value }
fn main() {
    let input: int = identity<int>(21)
    println(calc.double(input))
}
KUN
printf 'fn main() { println("demo smoke") }\n' >tests/smoke.kun
cat >Eggfile <<'EGG'
# keep header
app "demo" {
    version "0.1.0"; // keep version
    use "calc" "^0.1.0"
    /* keep block
       task ignored { unknown } */
    task ci { check; test; build }
    task show { run }
}
EGG
snapshot >"$tmp/before"
"$egg" plan >"$tmp/plan"
for word in demo 0.1.0 calc ci show; do grep -Fq "$word" "$tmp/plan" || fail "plan missing $word"; done
"$egg" export >"$tmp/app.toml"
snapshot >"$tmp/after"
cmp "$tmp/before" "$tmp/after"
cp "$tmp/app.toml" Egg.toml
reject plan
reject install
mv Egg.toml "$tmp/ambiguous.toml"
reject do missing
cp Eggfile "$tmp/good"
printf 'app "demo" { task ci { touch "%s/not-allowed" } }\n' "$tmp" >Eggfile
reject plan
reject do ci
[[ ! -e $tmp/not-allowed ]] || fail 'arbitrary action executed'
printf 'app "demo" { /* unterminated\n' >Eggfile
reject plan
cp "$tmp/good" Eggfile

"$egg" install >/dev/null
"$egg" install --locked >/dev/null
[[ ! -e .egg/deps/calc/Eggfile && ! -e .egg/build/demo ]] || fail 'installation ran project actions'
"$egg" do ci >"$tmp/ci"
grep -Fxq 'demo smoke' "$tmp/ci"
[[ $(.egg/build/demo) == 42 ]] || fail 'CI build'
"$egg" do show >"$tmp/show"
grep -Fxq 42 "$tmp/show"

cp Eggfile "$tmp/installed"
cp Egg.lock "$tmp/lock"
reject add 'absent@1.0.0'
cmp Eggfile "$tmp/installed"
cmp Egg.lock "$tmp/lock"
"$egg" remove calc >/dev/null
comments
[[ ! -e .egg/deps/calc ]] || fail 'remove left an installed dependency'
"$egg" add ../calc >/dev/null
comments
grep -Fq '../calc' Eggfile
grep -Fq 'path:../calc' Egg.lock
"$egg" install --locked >/dev/null
cp Egg.lock "$tmp/local.lock"
cp .egg/deps/calc/src/lib.kun "$tmp/installed-source"
printf 'pub fn double(x: int) -> int { return x * 3 }\n' >../calc/src/lib.kun
reject install --locked
cmp Egg.lock "$tmp/local.lock"
cmp .egg/deps/calc/src/lib.kun "$tmp/installed-source"
"$egg" update >/dev/null
cmp .egg/deps/calc/src/lib.kun ../calc/src/lib.kun
[[ $("$egg" run --locked) == 63 ]] || fail 'local update did not take effect'
[[ ! -e $tmp/dependency-ran ]] || fail 'dependency task executed'
comments
printf '%s\n' 'PASS: Eggfile grammar, read-only plans, isolated tasks, canonical pack, reversible edits and path locks.'
