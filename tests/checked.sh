#!/bin/sh
# Integer boundary behavior, frame protection, and checks shared by all engines.
set -eu
cd "$(dirname "$0")/.."
export LC_ALL=C
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 1' INT HUP TERM
fail() { cat "$tmp/log" >&2; printf 'FAIL: %s\n' "$*" >&2; exit 1; }
fault() {
    code=$1
    shift
    status=0
    "$@" >"$tmp/out" 2>"$tmp/log" || status=$?
    [ "$status" = 70 ] && [ ! -s "$tmp/out" ] && grep -Fq "Chicken $code" "$tmp/log" ||
        fail "$code: $* (status $status)"
}
expr() { printf '(fn main () (print %s))\n' "$1" >"$tmp/check.chh"; }
cli=bin/chicken
input=$tmp/check.chh
max='(+ (* 4294967295 4294967295) (* 4294967295 2))'
expr "$max"
[ "$("$cli" run --checked "$input")" = 18446744073709551615 ]
expr "(* $max 0)"
[ "$("$cli" run --checked "$input")" = 0 ]
expr "(+ $max 1)"
[ "$("$cli" run "$input")" = 0 ]
fault E0307 "$cli" run --checked "$input"
expr "(* $max 2)"
fault E0309 "$cli" run --checked "$input"
expr '(- 1 2)'
[ "$("$cli" run "$input")" = 18446744073709551615 ]
fault E0308 "$cli" run --checked "$input"
grep -Fq 'check.chh:1:21: Chicken E0308 in main: unsigned subtraction underflow' "$tmp/log"
fault E0308 "$cli" trace --checked "$input"
grep -Fq 'HCL call stack:' "$tmp/log"
"$cli" format "$input" >"$tmp/check.chh4"
"$cli" build --checked "$tmp/check.chh4" "$tmp/test"
fault E0308 "$tmp/test"
"$cli" object --checked "$tmp/check.chh4" "$tmp/code.cho"
"$cli" link "$tmp/test.cvm" "$tmp/code.cho"
fault E0308 seed/egg "$tmp/test.cvm"
cp "$tmp/log" "$tmp/vm"
fault E0308 bin/chicken-interpreter 9<"$tmp/test.cvm"
cmp "$tmp/log" "$tmp/vm"
expr '(at 0 0)'
fault E0310 "$cli" run "$input"
printf '(fn f () (return (call f)))\n(fn main () (drop (call f)))\n' >"$input"
fault E0311 "$cli" run "$input"
grep -Fq 'call frame capacity exceeded' "$tmp/log"
printf '%s\n' 'PASS: optional checked arithmetic and default wrap, native/VM/self-interpreter, invalid base and call frame limits.'
