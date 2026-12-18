#!/usr/bin/env bash
set -euo pipefail
tool=$(cd "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
export EGG_REGISTRY="$tmp/registry"
egg=$tool/bin/egg
cd "$tmp"
[[ $("$egg" --version) == "Egg 0.31.0 (Kun / Chicken 0.31.0)" ]]
"$egg" doctor >doctor.out
grep -Fxq 'Eggfile parser: OK' doctor.out
[[ ! -e .egg && ! -e Egg.lock && ! -e $EGG_REGISTRY ]]

# Simulate an incomplete installation without touching the original tools.
mkdir -p incomplete/bin
cp "$egg" incomplete/bin/egg
rc=0
./incomplete/bin/egg doctor >missing.out 2>missing.err || rc=$?
[[ $rc == 69 ]] && grep -Fq 'bin/egg-parse' missing.err || exit 1
./incomplete/bin/egg new legacy >/dev/null
[[ -f legacy/Egg.toml && ! -e legacy/Eggfile ]]
"$egg" new --eggfile app >/dev/null
cd app
bad() {
    printf '%s\n' "$1" >Eggfile
    rc=0
    "$egg" plan >"$tmp/out" 2>"$tmp/err" || rc=$?
    if [[ $rc != 65 || -s $tmp/out ]] || ! grep -Eq '^Eggfile:[0-9]+:[0-9]+:' "$tmp/err"; then
        printf 'FAIL: expected Eggfile error (%s)\n' "$1" >&2
        cat "$tmp/err" >&2
        exit 1
    fi
}
bad 'app "x" { use "ab-c" use "ab_c" }'
bad 'app "x" { use "x" }'
bad 'app "x" { use "lib" "^01.2.0" }'
bad 'app "x" { version "1.0" }'
bad 'app "x" { version "1.0.0" version "2.0.0" }'
bad 'app "x" { task ci {} }'
bad 'app "x" { task ci { test } task ci { build } }'
bad 'app "x" { task ci { publish } }'
bad 'app "x" { task ci { test } task release { ci build } }'
bad 'app "x" { task ci { run } } app "y" {}'
bad 'lib "x" { task ci { run } }'
bad 'app "x" { task ci { echo "hello" } }'
bad 'app "x" { use "a" from "" }'
bad 'app "x" { use "bad name" }'
bad 'app "x" { use "a" from "../a\nextra" }'
printf 'app "app" { task ci { test build } }\n' >Eggfile
printf 'fn main() { exit(2) }\n' >tests/smoke.kun
if "$egg" do ci >"$tmp/ci" 2>&1; then exit 1; fi
grep -Fq "task 'ci' stopped at 'test'" "$tmp/ci"
[[ ! -e .egg/build/app ]]
printf 'app "app" { task ci { build } }\n' >Eggfile
"$egg" do ci --locked >"$tmp/out"
[[ $(.egg/build/app) == "Hello, Kun!" ]]
printf 'app "app" { use "dep" from "../带 空格"; task ci { build } }\n' >Eggfile
"$egg" new --eggfile --lib --name dep "../带 空格" >/dev/null
"$egg" install >/dev/null
"$egg" remove dep >/dev/null
"$egg" plan | grep -q 'ci'
echo 'PASS: Eggfile diagnostics, name collisions, UTF-8 path edits and stop-on-error tasks.'
