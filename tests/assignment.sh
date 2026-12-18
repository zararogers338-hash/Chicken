#!/bin/sh
# Run from the unpacked release, without rebuilding the toolchain.
set -eu
cd "$(dirname "$0")/.."
export LC_ALL=C
tmp=$(mktemp -d "${TMPDIR:-/tmp}/chicken-assignment.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

fail() { printf 'FAIL: assignment: %s\n' "$*" >&2; exit 1; }
reject() {
    # The frontend streams output. Discard any incomplete feed on failure.
    rc=0
    bin/chicken-high <"$1" >/dev/null 2>"$tmp/err" || rc=$?
    [ "$rc" -eq 65 ] || fail "$1: expected compile error 65, got $rc"
    grep -Fq "Chicken E0102 at $3" "$tmp/err" &&
        grep -Fq "variable '$2' may be uninitialized" "$tmp/err" ||
        { cat "$tmp/err" >&2; fail "$1: incorrect diagnostic for $2"; }
}
reject_body() {
    printf '(fn main () %s)\n' "$2" >"$tmp/$1.chh"
    reject "$tmp/$1.chh" x '1:'
}

# In 0.10 the second call printed 42 from the first invocation's frame.
cat >"$tmp/stale.chh" <<'HCL'
(fn f (x)
    (if x (let n 42) (do))
    (print n))

(fn main ()
    (drop (call f 1))
    (putc 32)
    (drop (call f 0)))
HCL
reject "$tmp/stale.chh" n '3:12:'
bin/chicken-high-encode <"$tmp/stale.chh" >"$tmp/stale.chh4"
reject "$tmp/stale.chh4" n '21:1:'
rc=0
bin/chicken run "$tmp/stale.chh" >"$tmp/out" 2>"$tmp/err" || rc=$?
[ "$rc" -eq 65 ] && [ ! -s "$tmp/out" ] && grep -Fq E0102 "$tmp/err" ||
    fail 'run must reject the program before execution'

reject_body self '(let x (+ 1 x))'
reject_body self_root '(letch x (hatch x 0 0))'
reject_body set_rhs '(if 0 (let x 42) (set x (+ x 1)))'
reject_body nested '(if 1 (if 0 (let x 42) (do)) (set x 7)) (print x)'
reject_body loop '(while 0 (let x 1)) (print x)'
reject_body loop_read '(let i 0) (while (< i 2) (do (if i (let x 1) (do)) (print x) (set i (+ i 1))))'
reject_body root '(if 0 (letch x (hen)) (do)) (kfc) (print (alive x))'

# Exercise bit 62 and the carry into bit 63 when joining two full masks.
locals=
i=0
while [ "$i" -lt 62 ]; do
    locals="$locals (let v$i $i)"
    i=$((i+1))
done
reject_body slot63 "$locals (if 0 (let x 1) (do)) (print x)"
printf '(fn full () %s (if 0 (let x 1) (set x 88)) (return (+ v0 x)))\n' "$locals" >"$tmp/good.chh"
cat >>"$tmp/good.chh" <<'HCL'
(fn choose (flag)
    (if flag (let n 42) (set n 0))
    (return n))
(fn early (flag)
    (if flag (let a 31) (return 8))
    (if flag (let b 11) (exit 90))
    (return (+ a b)))
(fn root (flag)
    (if flag (letch obj (cock)) (set obj (hen)))
    (kfc)
    (return (alive obj)))
(fn line (value) (print value) (putc 10))
(fn main ()
    (drop (call line (call choose 1)))
    (drop (call line (call choose 0)))
    (drop (call line (call early 0)))
    (drop (call line (call early 1)))
    (drop (call line (call root 1)))
    (drop (call line (call root 0)))
    (while 0 (let x 1))
    (set x 9)
    (drop (call line x))
    (let i 0)
    (while (< i 2)
        (do (if i (let v 2) (set v 1))
            (drop (call line v))
            (set i (+ i 1))))
    (drop (call line (call full))))
HCL
printf '%s\n' 42 0 8 42 1 1 9 1 2 88 >"$tmp/expected"
bin/chicken-high-encode <"$tmp/good.chh" >"$tmp/good.chh4"
for ext in chh chh4; do
    bin/chicken run "$tmp/good.$ext" >"$tmp/out"
    cmp "$tmp/expected" "$tmp/out" || fail "$ext output mismatch"
done
printf '%s\n' 'PASS: HCL definite assignment, both source forms, branches, loops, early exits, KFC roots, slot 63.'
