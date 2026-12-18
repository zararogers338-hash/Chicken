#!/bin/sh
# Verify user-visible behavior of the opt-in B-29 native profile.
set -eu
cd "$(dirname "$0")/.."
root=$PWD
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
trap 'exit 1' HUP INT TERM
kun=$root/bin/kun
export KUN_CACHE_DIR="$d/cache"
unset KUN_NATIVE_BACKEND KUN_REFERENCE KUN_ARRAY_BACKEND KUN_B29_SIMD
mkdir -p "$d/path with spaces"
cd "$d/path with spaces"
cp "$root/examples/b29.kun" '起飞.demo.kun'
printf '2684993572\n329001467\n' >expected
expect() {
    expected_status=$1
    shift
    rc=0
    "$@" >rejected.out 2>rejected.err || rc=$?
    test "$rc" = "$expected_status" || { cat rejected.err >&2; echo "Expected $expected_status; got $rc" >&2; exit 1; }
    ! grep -Fq 'Ready for takeoff' rejected.err
}
"$kun" help | grep -Fq -- '--b29'
"$kun" build --b29 '起飞.demo.kun' >output 2>msg
test ! -s output
grep -Fq 'B-29 Superfortress' msg
grep -Fq 'Ready for takeoff.' msg
test "$(tail -c4 '起飞.demo')" = CHN3
./起飞.demo >demo
cmp expected demo
"$kun" build --opt-stats -O3 -O '起飞.demo.kun' short >output 2>stats
test ! -s output
grep -Eq 'ssa_loops=[1-9][0-9]* .*ssa_reused=[1-9][0-9]* .*b29_simd=[1-9]' stats
cmp '起飞.demo' short
KUN_REFERENCE=1 "$kun" build -O3 '起飞.demo.kun' canonical 2>msg
cmp short canonical
"$kun" build --checked --b29 '起飞.demo.kun' checked 2>msg
./checked >result
cmp expected result
"$kun" run '起飞.demo.kun' >result
cmp expected result
"$kun" build -O '起飞.demo.kun' legacy 2>msg
test ! -s msg
./legacy >result
cmp expected result
expect 73 "$kun" build -O3 '起飞.demo.kun'
expect 73 "$kun" build -O3 --force '起飞.demo.kun' '起飞.demo.kun'
expect 64 "$kun" build '起飞.demo.kun'
expect 64 "$kun" bytecode --b29 '起飞.demo.kun' wrong.cvm
expect 64 "$kun" run -O3 '起飞.demo.kun'
expect 64 env KUN_NATIVE_BACKEND=legacy "$kun" build -O3 '起飞.demo.kun' wrong
printf 'fn main() { println(missing) }\n' >broken.kun
expect 65 "$kun" build --b29 --force broken.kun short
cmp short canonical
"$kun" build -O3 --force '起飞.demo.kun' short 2>msg
cmp short canonical
echo 'PASS: B-29 CLI aliases, implicit output, flags, publication safety, VM, reference and ordinary -O compatibility.'
"$kun" build --b29 "$root/examples/modules/main.kun" multi 2>msg
test "$(./multi)" = '坤语言42'
"$kun" format '起飞.demo.kun' >simple.chh4
"$root/bin/chicken" build --b29 simple.chh4 2>msg
./simple >result
cmp expected result
"$kun" build -O3 --opt-stats "$root/examples/add.kun" tiny 2>stats
grep -Eq 'B-29 CHN3: ssa_loops=0 .*b29_simd=0 ' stats
test "$(./tiny)" = 42
echo 'PASS: B-29 multi-module builds, four-glyph HCL, and a truthful no-site report.'
