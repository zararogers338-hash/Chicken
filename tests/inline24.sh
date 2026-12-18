#!/bin/sh
# Cross-check private scalar inlining, root cleanliness, and local forwarding.
set -eu
cd "$(dirname "$0")/.."
export LC_ALL=C
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
src=tests/inline24.kun
kun=$PWD/bin/kun
"$kun" bytecode "$src" "$tmp/plain.cvm"
"$kun" bytecode --opt-stats "$src" "$tmp/opt.cvm" 2>"$tmp/stats"
for flag in inlined=3 scalar_slots=1 'clean_resets=[1-9]' 'forwarded=[1-9]'; do
    grep -Eq "$flag" "$tmp/stats" || { cat "$tmp/stats" >&2; exit 1; }
done
printf '1353400\n' >"$tmp/want"
for build in plain opt; do
    seed/egg-system --trace "$tmp/$build.cvm" >"$tmp/output" 2>"$tmp/$build.steps"
    cmp "$tmp/want" "$tmp/output"
done
plain=$(wc -l <"$tmp/plain.steps")
opt=$(wc -l <"$tmp/opt.steps")
test "$opt" -lt "$plain"
"$kun" build -O "$src" "$tmp/native"
"$tmp/native" >"$tmp/output"
cmp "$tmp/want" "$tmp/output"
"$kun" ir -O "$src" >"$tmp/ir"
grep -Eq 'IADD +affine 3:' "$tmp/ir"
grep -Eq 'IMUL +square 10:' "$tmp/ir"
grep -Eq 'JZ kun24_limit_' "$tmp/ir"
printf 'PASS: private scalar inlining, temporary slots, KFC reset analysis and forwarding, %d -> %d executed instructions.\n' "$plain" "$opt"

cat >"$tmp/edges.kun" <<'KUN'
fn observed(n: int) -> int { print(n); return n }
fn square(n: int) -> int { return n * n }
fn diff(a: int, b: int) -> int { return a - b }
fn reverse(a: int, b: int) -> int { return b - a }
fn second(a: int, b: int) -> int { return b }
fn variable(x: int) -> int { let n = x + 1; return n + n }
fn product(x: float, y: float) -> float { return x * y }
fn name(s: string) -> string { return s }
fn main() {
    println(square(observed(5)))
    println(diff(observed(8), observed(6)))
    println(reverse(1, 9))
    println(second(1, 2))
    println(variable(2))
    println(product(0.25, 0.5))
    println(square(int(read())))
    let live = array(string, 2)
    let i = 0
    while i < 20 {
        if i == 0 {
            live[0] = name("游隼")
        } else {
            live[1] = name("信天翁")
        }
        let more = array(int, 16)
        more[0] = i
        kfc()
        i = i + 1
    }
    println(live[0])
    println(live[1])
}
KUN
printf '%s\n' 525 862 8 2 6 0.125 4225 游隼 信天翁 >"$tmp/want"
printf A | "$kun" run --checked "$tmp/edges.kun" >"$tmp/plain"
printf A | "$kun" run --checked -O "$tmp/edges.kun" >"$tmp/opt"
"$kun" build --checked -O "$tmp/edges.kun" "$tmp/edges"
printf A | "$tmp/edges" >"$tmp/native-output"
for actual in plain opt native-output; do cmp "$tmp/want" "$tmp/$actual"; done
echo 'PASS: argument order and side effects, repeated and unused parameters, floating values, branches and live KFC references.'

fault() {
    code=$1
    shift
    rc=0
    "$@" >"$tmp/out" 2>"$tmp/err" || rc=$?
    if [ "$rc" -ne 70 ] || ! grep -q "$code" "$tmp/err"; then
        cat "$tmp/err" >&2
        exit 1
    fi
}
cat >"$tmp/overflow.kun" <<'KUN'
fn increment(x: int) -> int {
    return x + 1
}
fn main() { println(increment(int(9223372036854775807u))) }
KUN
fault E0313 "$kun" run --checked -O "$tmp/overflow.kun"
fault E0313 "$kun" trace -O "$tmp/overflow.kun"
grep -Fq 'overflow.kun:2:14' "$tmp/err"
"$kun" build -O "$tmp/overflow.kun" "$tmp/overflow"
fault E0313 "$tmp/overflow"
cat >"$tmp/rec.kun" <<'KUN'
fn one(a: int) -> int { return a + 1 }
fn seq(i: int) -> int {
    let n = one(i)
    if n > 3500 { return n }
    return seq(n)
}
fn main() { println(seq(0)) }
KUN
fault E0311 "$kun" run "$tmp/rec.kun"
cp "$tmp/err" "$tmp/original"
fault E0311 "$kun" run -O "$tmp/rec.kun"
cmp "$tmp/original" "$tmp/err"
grep -q 'E0311 in one' "$tmp/err"
echo 'PASS: inlined numeric errors retain the operator location; deep recursion preserves the original leaf frame capacity fault.'
