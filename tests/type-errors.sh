#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export LC_ALL=C
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
trap 'exit 1' INT TERM HUP
fail() { cat "$tmp/log" >&2; printf 'FAIL: %s\n' "$*" >&2; exit 1; }
reject() {
    printf '(typed)\n%s\n' "$2" >"$tmp/error.chh"
    bin/chicken format "$tmp/error.chh" >"$tmp/error.chh4"
    for ext in chh chh4; do
        rc=0
        bin/chicken check "$tmp/error.$ext" >"$tmp/out" 2>"$tmp/log" || rc=$?
        [ "$rc" = 65 ] && [ ! -s "$tmp/out" ] && grep -Fq "Chicken $1:" "$tmp/log" ||
            fail "expected $1, got $rc for $2"
        if [ "$ext" = chh ] && [ "$#" = 3 ]; then
            grep -Fq "$3" "$tmp/log" || fail "missing detail $3"
        fi
    done
}
bad() { reject "$1" "(fn main () $2)"; }
reject E0503 '(fn main () (let x 1) (set x 1.1))' 'error.chh:2:30: Chicken E0503: expected int, got float'
reject E0503 '(fn main () (drop (call f 2.0))) (fn f ((int v)) (print v))' 'error.chh:2:27: Chicken E0503: expected int, got float'
reject E0503 '(fn f ((int x)) float (return x)) (fn main ())'
reject E0503 '(struct x (int a)) (struct y (int a)) (fn main () (let (x a) (new y 1)))' "expected 'x', got 'y'"
reject E0503 '(struct p (int x)) (fn main () (let v (new p 1)) (put v x true))'
reject E0503 '(fn f ((bool b)) int (return 1)) (fn main () (print (call f (call g 1)))) (fn g ((int x)) int (return x))'
bad E0503 '(if 1 (do) (do))'
bad E0503 '(while 1 (do))'
bad E0503 '(print (+ 1 1u))'
bad E0503 '(print (or true 3))'
bad E0503 '(print (not 1))'
bad E0503 '(let a (array float 2)) (store a 0 1)'
bad E0503 '(print (alive 12))'
bad E0503 '(letch bird 2)'
bad E0504 '(let (unlisted n) 1)'
reject E0505 '(fn f ()) (fn main () (let x (call f)))'
bad E0506 '(print (+ true false))'
bad E0506 '(print (% 2.5 0.5))'
bad E0507 '(print (at "123" 1.5))'
bad E0508 '(text 1)'
bad E0509 '(print (array int 2))'
reject E0510 '(fn f ((bool b)) int (if b (return 1) (do))) (fn main ())'
reject E0510 '(fn f () int (while true (return 1))) (fn main ())'
bad E0511 '(print (field 3 y))'
reject E0512 '(struct p (int x) (bool x)) (fn main ())'
reject E0513 '(struct p (int x)) (fn main () (print (field (new p 2) z)))'
reject E0514 '(struct p (int x)) (fn main () (drop (new p 1 2)))'
reject E0514 '(struct p (int x)) (fn main () (drop (new p)))'
reject E0515 '(struct p (int x)) (struct p (int y)) (fn main ())'
reject E0516 '(fn main ()) (struct p (float x))'
bad E0517 '(store "abc" 1 (as byte 99))'
bad E0517 '(store 2 1 1)'
bad E0518 '(print (as int true))'
bad E0519 '(let false true)'
reject E0521 '(struct empty) (fn main ())'
reject E0522 '(typed) (fn main ())'
# 0.13 supports rooted ch fields. Integers still cannot masquerade as handles.
reject E0503 '(struct nest (ch bird)) (fn main () (drop (new nest 1)))'
bad E0503 '(let a (array ch 1)) (store a 0 17)'
bad E0517 '(drop (resize "text" 5))'
bad E0507 '(drop (resize (array int 1) 1.5))'
reject E0525 '(lib) (export f 1) (struct p (int x)) (fn f ((p v)) int (return 0))'
reject E0102 '(fn main () (if true (let x 1) (do)) (print x))'
reject E0202 '(fn f ((int x)) int (return x)) (fn main () (print (call f)))'
printf '(fn main () (print -1))\n' >"$tmp/error.chh"
rc=0
bin/chicken check "$tmp/error.chh" >"$tmp/out" 2>"$tmp/log" || rc=$?
[ "$rc" = 65 ] && grep -Fq E0502 "$tmp/log" || fail 'typed syntax without marker'
trap_case() {
    printf '(typed)\n(fn main () (print %s))\n' "$2" >"$tmp/error.chh"
    rc=0
    bin/chicken run "$tmp/error.chh" >"$tmp/out" 2>"$tmp/log" || rc=$?
    [ "$rc" = 70 ] && [ ! -s "$tmp/out" ] && grep -Fq "$1" "$tmp/log" ||
        fail "$2 did not trap as $1"
}
trap_case E0303 '(/ 1.0 -0.0)'
trap_case E0304 '(% -3 0)'
trap_case E0312 '(as byte 256)'
trap_case E0312 '(as uint -1)'
trap_case E0312 '(as uint -1.0)'
trap_case E0312 '(as int 18446744073709551615u)'
trap_case E0313 '(+ 9223372036854775807i 1)'
trap_case E0313 '(/ -9223372036854775808 -1)'
trap_case E0313 '(* -9223372036854775808 -1)'
printf '(typed)\n(fn main () (let f 1.0) (while true (set f (* f 100000000000000.0))))\n' >"$tmp/grow.chh"
rc=0
bin/chicken run "$tmp/grow.chh" >"$tmp/out" 2>"$tmp/log" || rc=$?
[ "$rc" = 70 ] && grep -Fq E0314 "$tmp/log" || fail 'nonfinite float'
cat >"$tmp/strings.chh" <<'HCL'
(typed)
(struct inner (string name))
(struct outer (inner row))
(fn main ()
    (let a (array string 4))
    (print (len (at a 3)))
    (print (= "" (at a 0)))
    (let w (new outer (new inner "ok")))
    (put (field w row) name "yes")
    (print (field (field w row) name)))
HCL
[ "$(bin/chicken run "$tmp/strings.chh")" = '0trueyes' ] || fail 'empty strings and nested struct'
printf '%s\n' 'PASS: static rejection in both source forms, cast and arithmetic traps, empty strings and nested structs.'
