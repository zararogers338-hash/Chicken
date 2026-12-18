#!/bin/sh
# Execute from an unpacked release. No network, user workspace or user cache.
set -eu
cd "$(dirname "$0")/.."
export LC_ALL=C
kun=$PWD/bin/kun
egg=$PWD/bin/egg
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
export EGG_REGISTRY=$tmp/registry
expect_rc() {
    expected=$1; shift
    rc=0
    "$@" >"$tmp/rejected" 2>"$tmp/err" || rc=$?
    if [ "$rc" != "$expected" ]; then
        cat "$tmp/err" >&2
        echo "unexpected exit $rc (wanted $expected)" >&2
        exit 1
    fi
}
sample=examples/optimize.kun
"$kun" check -O "$sample" >/dev/null
"$kun" ir "$sample" >"$tmp/plain.ir"
"$kun" ir -O "$sample" >"$tmp/opt.ir"
grep -q '^Kun IR .* unoptimized ' "$tmp/plain.ir"
grep -q '^Kun IR .* optimized ' "$tmp/opt.ir"
grep -Eq '^bb[0-9]+ .* -> bb' "$tmp/opt.ir"
grep -Eq 'LIT 42 +count [0-9]+:' "$tmp/opt.ir"
grep -Eq 'IMUL +count [0-9]+:' "$tmp/plain.ir"
"$kun" bytecode "$sample" "$tmp/base.cvm"
"$kun" bytecode --opt-stats "$sample" "$tmp/optimized.cvm" 2>"$tmp/stats"
grep -Eq '^Kun opt: .*folded=[1-9].*identity=[1-9].*branches=[1-9].*dead_blocks=[1-9]' "$tmp/stats"
"$kun" bytecode --force -O "$sample" "$tmp/stable.cvm"
cmp "$tmp/optimized.cvm" "$tmp/stable.cvm"
"$kun" build -O "$sample" "$tmp/native"
printf '1840\n' >"$tmp/expected"
"$tmp/native" >"$tmp/native.out"
cmp "$tmp/native.out" "$tmp/expected"
for run in base optimized; do
    seed/egg-system --trace "$tmp/$run.cvm" >"$tmp/$run.out" 2>"$tmp/$run.steps"
    cmp "$tmp/$run.out" "$tmp/expected"
done
[ "$(wc -c <"$tmp/optimized.cvm")" -lt "$(wc -c <"$tmp/base.cvm")" ]
[ "$(wc -l <"$tmp/optimized.steps")" -lt "$(wc -l <"$tmp/base.steps")" ]
"$kun" trace -O "$sample" >"$tmp/traced" 2>"$tmp/trace"
cmp "$tmp/traced" "$tmp/expected"
grep -Eq 'examples/optimize.kun:3:[0-9]+[[:space:]]count' "$tmp/trace"
"$kun" format "$sample" >"$tmp/demo.chh4"
bin/chicken run --checked -O "$tmp/demo.chh4" >"$tmp/chh4"
cmp "$tmp/chh4" "$tmp/expected"
printf 'PASS: -O produced identical VM, ELF, trace and four-glyph results. CHV1 bytes %s -> %s, executed instructions %s -> %s.\n' \
    "$(wc -c <"$tmp/base.cvm")" "$(wc -c <"$tmp/optimized.cvm")" \
    "$(wc -l <"$tmp/base.steps")" "$(wc -l <"$tmp/optimized.steps")"

# Keep values produced by operations with effects, including exceptions.
cat >"$tmp/effects.kun" <<'KUN'
fn observe(x: int) -> int {
    print("seen ")
    return x
}
fn main() {
    println(observe(77) * 0)
    println(-15 / 4)
    println(-15 % 4)
    println(0u - 1u)
    if false { println(1 / 0) }
    let bird = hen()
    let birds = List<ch>()
    birds.push(bird)
    kfc()
    println(alive(birds.get(0)))
    println(0.125 + 0.25)
    println(read() + 0u)
    println(read())
}
KUN
printf 'seen 0\n-3\n-3\n18446744073709551615\ntrue\n0.375\n65\n66\n' >"$tmp/e"
printf AB | "$kun" run --opt "$tmp/effects.kun" >"$tmp/e1"
cmp "$tmp/e" "$tmp/e1"
for expr in '1 / 0' '-9223372036854775808 / -1' 'int(9223372036854775807u) + 1' \
            '18446744073709551615u + 1u' '0u - 1u' '18446744073709551615u * 2u'; do
    printf 'fn main() {\n    println(%s)\n}\n' "$expr" >"$tmp/fault.kun"
    expect_rc 70 "$kun" run --checked "$tmp/fault.kun"
    cp "$tmp/err" "$tmp/original"
    expect_rc 70 "$kun" run -O --checked "$tmp/fault.kun"
    cmp "$tmp/err" "$tmp/original"
done
printf 'fn main() { println(42 / 0) }\n' >"$tmp/fault.kun"
expect_rc 70 "$kun" trace -O "$tmp/fault.kun"
grep -Fq 'fault.kun:1:24' "$tmp/err"
printf 'keep\n' >"$tmp/target"
printf 'fn main() { let x: int = false }\n' >"$tmp/bad.kun"
expect_rc 65 "$kun" build -O --force "$tmp/bad.kun" "$tmp/target"
grep -qx keep "$tmp/target"
expect_rc 65 "$kun" ir -O "$tmp/bad.kun"
[ ! -s "$tmp/rejected" ]
expect_rc 64 "$kun" run -O "$tmp/base.cvm"
printf '%s\n' 'PASS: stack IR preserves unsigned and signed faults, source positions, floating operations, effects, KFC roots and failed builds.'

# Exercise separate compilation: type markers, public roots, cache variants.
printf '(typed) (extern inc 17 (int) int) (fn main () (print (call inc 41)))\n' >"$tmp/entry.chh"
printf '(typed) (lib) (export f 17) (fn f ((int x)) int (return (+ x 1)))\n' >"$tmp/lib.chh"
printf '(typed) (lib) (export f 17) (fn f ((uint x)) int (return (as int x)))\n' >"$tmp/wrong.chh"
for unit in entry lib wrong; do
    "$kun" object -O "$tmp/$unit.chh" "$tmp/$unit.cho"
done
expect_rc 65 "$kun" link "$tmp/mismatch.cvm" "$tmp/entry.cho" "$tmp/wrong.cho"
grep -q 'LINK 4' "$tmp/err"
"$kun" link "$tmp/link.cvm" "$tmp/entry.cho" "$tmp/lib.cho"
[ "$("$kun" run "$tmp/link.cvm")" = 42 ]
"$kun" ir -O examples/modules/main.kun >"$tmp/project.ir"
[ "$(grep -c '^unit ' "$tmp/project.ir")" -eq 3 ]
"$kun" trace -O examples/modules/main.kun >"$tmp/mod" 2>"$tmp/modtrace"
grep -Fq 'arithmetic.kun:' "$tmp/modtrace"
grep -Fxq '坤语言42' "$tmp/mod"
cd "$tmp"
"$egg" new --eggfile optimize >/dev/null
cd optimize
"$egg" build >/dev/null
cp .egg/build/optimize "$tmp/unoptimized"
"$egg" build -O --locked --verbose >/dev/null 2>"$tmp/rebuild"
grep -q '^compile ' "$tmp/rebuild"
[ "$(wc -c <.egg/build/optimize)" -lt "$(wc -c <"$tmp/unoptimized")" ]
"$egg" build --locked -O --verbose >/dev/null 2>"$tmp/cached"
grep -q '^cached ' "$tmp/cached"
"$egg" ir --locked -O >"$tmp/egg.ir"
grep -q '^Kun IR .* optimized' "$tmp/egg.ir"
"$egg" do ci --locked -O >/dev/null
[ "$("$egg" run -O --locked)" = 'Hello, Kun!' ]
printf '%s\n' 'PASS: optimized CHO1 public signatures, module IR/trace, Egg cache separation and Eggfile tasks.'
