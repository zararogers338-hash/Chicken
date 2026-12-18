#!/bin/sh
# Run against the installed tools, not a module-concatenation test harness.
set -eu
cd "$(dirname "$0")/.."
export LC_ALL=C
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
trap 'exit 1' INT TERM HUP
cli="$PWD/bin/kun"
fail(){ printf 'FAIL: stdlib: %s\n' "$*" >&2; exit 1; }
bad() {
    printf '%s\n' "$1" >"$tmp/fault.kun"
    rc=0
    "$cli" check "$tmp/fault.kun" >"$tmp/out" 2>"$tmp/err" || rc=$?
    [ "$rc" = 65 ] && [ ! -s "$tmp/out" ] && grep -Fq "$2" "$tmp/err" ||
        { cat "$tmp/err" >&2; fail "$2"; }
}
bad 'import std.missing
fn main() {}' 'unknown bundled module'
bad 'fn main() { println(math.sqrt(4.0)) }' 'module not imported'
bad 'fn main() {}
import std.math' 'put imports before'
bad 'import std.math
fn main() { println(math.sqrt(9)) }' 'fault.kun:2:31: Kun E0503'
bad 'import std.math
fn main() { println(math.no_such_function(1.0)) }' 'undefined function'
bad 'fn main() { println(freeze("hi", 1)) }' 'expected bytes, got string'
cat >"$tmp/freeze.kun" <<'KUN'
fn main() {
    let a = array(byte, 3)
    a[0] = byte(65)
    a[2] = byte(66)
    let b = freeze(a, 3)
    a[0] = byte(70)
    gcstep(1)
    if b != "A\0B" || freeze(a, 0) != "" || freeze(a, 1) != "F" { exit(91) }
    if read() == 88u { println(freeze(a, -1)) }
    if read() == 89u { println(freeze(a, 4)) }
}
KUN
"$cli" build "$tmp/freeze.kun" "$tmp/freeze"
"$tmp/freeze" </dev/null
for m in X ZY; do
    rc=0
    printf '%s' "$m" | "$tmp/freeze" >"$tmp/out" 2>"$tmp/err" || rc=$?
    [ "$rc" = 70 ] && grep -Fq E0317 "$tmp/err" || fail 'invalid byte length'
done
"$cli" std >"$tmp/std"
[ "$(wc -l <"$tmp/std")" -eq 22 ] || fail 'module listing'
grep -Fxq std.num "$tmp/std" || fail 'std.num not listed'
grep -Fxq std.table "$tmp/std" || fail 'std.table not listed'
"$cli" std math random math >"$tmp/book.chh"
printf '(fn main () (print (call math_hypot 3.0 4.0)))\n' >>"$tmp/book.chh"
[ "$(bin/chicken run "$tmp/book.chh")" = 5.0 ] || fail 'typed Chicken prefix'

# Preserve user file locations as well as the actual library source position.
mkdir "$tmp/outside path"
cat >"$tmp/outside path/probe.kun" <<'KUN'
/* import std.missing */
import std.math; import std.math
struct user_data { x: float }
fn main() {
    let p = new user_data(4.0)
    println(math.sqrt(p.x))
}
KUN
(cd "$tmp/outside path" && "$cli" trace probe.kun >result 2>trace)
[ "$(cat "$tmp/outside path/result")" = '2.0' ] || fail 'import outside project'
grep -Fq 'probe.kun:6:' "$tmp/outside path/trace"
grep -Fq 'stdlib/kun/math.kun:' "$tmp/outside path/trace"
# A long typed source crosses the former one-byte-per-cell limit. Exercise
# all eight tail lengths, including an EOF immediately after the last token.
for n in 0 1 2 3 4 5 6 7; do
    { printf '(typed)\n#'; head -c "$((700000+n))" /dev/zero | tr '\000' x; printf '\n(fn main () (print 42))'; } >"$tmp/packed.chh"
    [ "$(bin/chicken run "$tmp/packed.chh")" = 42 ] || fail "packed replay $n"
done
printf '%s\n' 'PASS: standard imports, type errors, diagnostics, immutable byte snapshots and packed source replay.'
# Reproduce the same held-out predictions, including four-glyph and nested VM.
"$cli" run examples/learn.kun >"$tmp/direct"
grep -Fx 'train=16 test=4' "$tmp/direct"
grep -Fx 'test RMSE=0.0339738811642897' "$tmp/direct"
"$cli" build examples/learn.kun "$tmp/learn"
"$tmp/learn" >"$tmp/native"
cmp "$tmp/direct" "$tmp/native"
bin/learn >"$tmp/prebuilt"
cmp "$tmp/direct" "$tmp/prebuilt"
"$cli" format examples/learn.kun >"$tmp/all.chh4"
bin/chicken run "$tmp/all.chh4" >"$tmp/pure"
cmp "$tmp/direct" "$tmp/pure"
bin/kun-front <examples/learn.kun >"$tmp/high"
bin/kun-high <"$tmp/high" >"$tmp/low"
cat view/aviary.feed >>"$tmp/low"
bin/chicken-feed <"$tmp/low" >"$tmp/core"
bin/chickenc <"$tmp/core" >"$tmp/net.cvm"
bin/chicken-interpreter 9<"$tmp/net.cvm" >"$tmp/nested"
cmp "$tmp/direct" "$tmp/nested"
printf '%s\n' 'PASS: CSV, typed data validation, split, training and test RMSE agree in VM, native, canonical and nested VM.'
