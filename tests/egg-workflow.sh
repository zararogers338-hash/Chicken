#!/usr/bin/env bash
# Exercise two real projects with an isolated local registry and no downloads.
set -euo pipefail
export LC_ALL=C
unset CDPATH
egg="$PWD/bin/egg"
tmp=$(mktemp -d /tmp/egg-workflow.XXXXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 130' INT
trap 'exit 143' HUP TERM
export EGG_REGISTRY="$tmp/registry with spaces"
mkdir "$tmp/project space"
cd "$tmp/project space"
: >"$tmp/err"
fail() { printf 'FAIL: egg workflow: %s\n' "$*" >&2; cat "$tmp/err" >&2; exit 1; }

reject() {
    if "$egg" "$@" >"$tmp/out" 2>"$tmp/err"; then fail "egg $* unexpectedly succeeded"; fi
}
pinned() {
    grep -Fq $'pkg\tcalc\t'"$1"$'\t' Egg.lock || fail "calc $1 missing from lock"
    grep -Fq $'\t'"$2" Egg.lock || fail "wrong source for calc $1"
}
run_locked() {
    "$egg" run --locked >"$tmp/run"
    grep -Fxq "$1" "$tmp/run" || fail "expected program output $1"
}
native() {
    [[ -x .egg/build/demo ]] || fail 'no native program'
    [[ $(.egg/build/demo) == "$1" ]] || fail "wrong native result, expected $1"
}
library() {
    printf 'pub fn answer() -> int { return %s }\n' "$1" >src/lib.kun
    printf 'import local.lib as api\nfn main() { if api.answer() != %s { exit(21) } }\n' \
        "$1" >tests/smoke.kun
}
smoke() {
    printf 'import calc\nfn main() { if calc.answer() != %s { exit(22) } }\n' \
        "$1" >tests/smoke.kun
}

"$egg" new --lib calc >"$tmp/new-lib"
"$egg" new demo >"$tmp/new-app"
[[ -f calc/src/lib.kun && -f demo/src/main.kun ]] || fail 'new project layout'
mkdir -p calc/tests demo/tests
archive="$tmp/initial release.egg"
original="$EGG_REGISTRY/calc/0.1.0.egg"
(
    cd calc
    library 42
    "$egg" check
    "$egg" pack "$archive"
    "$egg" publish "$archive"
    cmp "$archive" "$original"
) >"$tmp/publish"

cd demo
"$egg" add 'calc@^0.1.0' >"$tmp/add"
"$egg" install --locked >"$tmp/install"
pinned 0.1.0 registry
cp Egg.lock "$tmp/initial.lock"
cp Egg.toml "$tmp/initial.toml"
printf 'import calc\nfn main() { println(calc.answer()) }\n' >src/main.kun
smoke 42
"$egg" check >"$tmp/check"
"$egg" build >"$tmp/build"
native 42
run_locked 42
"$egg" test >"$tmp/pass"
smoke 99
reject test
smoke 42
"$egg" test >"$tmp/pass"

# An unchanged graph reuses both objects. Editing only the main program
# must regenerate its object and keep the library's existing object.
"$egg" build --verbose >"$tmp/build" 2>"$tmp/err"
grep -Eq '^cached .*/src/main[.]kun$' "$tmp/err" || fail 'main cache miss'
grep -Eq '^cached .*/calc/src/lib[.]kun$' "$tmp/err" || fail 'library cache miss'
printf 'import calc\nfn main() { println(calc.answer() + 1) }\n' >src/main.kun
"$egg" build --verbose >"$tmp/build" 2>"$tmp/err"
grep -Eq '^compile .*/src/main[.]kun$' "$tmp/err" || fail 'main cache not invalidated'
grep -Eq '^cached .*/calc/src/lib[.]kun$' "$tmp/err" || fail 'unchanged library recompiled'
native 43

reject add 'absent@1.0.0'
cmp "$tmp/initial.toml" Egg.toml || fail 'failed add changed manifest'
cmp "$tmp/initial.lock" Egg.lock || fail 'failed add changed lock'
run_locked 43

# Publishing different bytes at the same version fails. A new compatible
# version is available only after an explicit update of the old solution.
(
    cd ../calc
    library 50
    reject publish
    cmp "$archive" "$original"
    sed -i 's/0[.]1[.]0/0.1.1/' Egg.toml
    "$egg" publish
    [[ -f "$EGG_REGISTRY/calc/0.1.1.egg" ]] || fail 'missing patch release'
) >"$tmp/upgrade"
"$egg" install --locked >"$tmp/install"
cmp "$tmp/initial.lock" Egg.lock || fail 'locked install floated to the new release'
run_locked 43
"$egg" update >"$tmp/update"
pinned 0.1.1 registry
run_locked 51

# Reuse the same library as a path dependency. Editing its sources without
# changing the version must invalidate the locked snapshot, not mutate it.
"$egg" remove calc >"$tmp/remove"
if grep -Eq '^calc[[:space:]]*=' Egg.toml || grep -Fq $'pkg\tcalc\t' Egg.lock; then
    fail 'remove left calc in project dependencies'
fi
[[ ! -e .egg/deps/calc ]] || fail 'remove left the installed library'
"$egg" add ../calc >"$tmp/path"
pinned 0.1.1 'path:../calc'
cp Egg.lock "$tmp/path.lock"
cp .egg/deps/calc/src/lib.kun "$tmp/snapshot"
run_locked 51
(cd ../calc; library 60)
reject install --locked
cmp "$tmp/path.lock" Egg.lock || fail 'stale path changed lock'
cmp "$tmp/snapshot" .egg/deps/calc/src/lib.kun || fail 'stale path changed snapshot'
"$egg" update >"$tmp/update"
cmp ../calc/src/lib.kun .egg/deps/calc/src/lib.kun
if cmp -s "$tmp/path.lock" Egg.lock; then fail 'new source bytes did not change lock'; fi
run_locked 61
smoke 60
"$egg" test >"$tmp/pass"
cmp "$archive" "$original"
printf '%s\n' 'PASS: Egg CLI package lifecycle, lock/update, build cache, failed test and add, local source refresh.'
