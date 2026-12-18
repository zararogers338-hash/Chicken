#!/bin/sh
# Link typed callers and libraries independently, with unchanged CHO1 records.
set -eu
cd "$(dirname "$0")/.."
export LC_ALL=C
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' 0
trap 'exit 1' HUP INT TERM

reject_types() {
    cat "$@" >"$tmp/modules"
    rc=0
    bin/chicken-link <"$tmp/modules" >"$tmp/refused" 2>"$tmp/err" || rc=$?
    if [ "$rc" != 65 ] || [ -s "$tmp/refused" ] || ! cmp -s "$tmp/link4" "$tmp/err"; then
        printf 'FAIL: expected LINK 4 and no output from %s, got status %s\n' "$*" "$rc" >&2
        cat "$tmp/err" >&2
        exit 1
    fi
}
printf 'LINK 4\n' >"$tmp/link4"

cat >"$tmp/main.chh" <<'HCL'
(typed)
(extern twice 17 (int) int)
(extern mix 18 (float int) float)
(extern echo 19 (string))
(extern answer 20 () int)
(extern first 21 (ints) int)
(fn main ()
    (print (call twice -7)) (putc 32)
    (print (call mix 0.5 -2)) (putc 32)
    (drop (call echo "ok")) (putc 32)
    (let a (array int 1))
    (store a 0 (call answer))
    (print (call first a)) (putc 10))
HCL
cat >"$tmp/math.chh" <<'HCL'
(typed)
(lib)
(export f 17)
(export g 18)
(export show 19)
(export value 20)
(export head 21)
(fn f ((int n)) int (return (+ n n)))
(fn g ((float x) (int y)) float (return (+ x (as float y))))
(fn show ((string s)) (text s))
(fn value () int (return 42))
(fn head ((ints xs)) int (return (at xs 0)))
HCL
bin/chicken format "$tmp/math.chh" >"$tmp/math.chh4"
bin/chicken object "$tmp/main.chh" "$tmp/main.cho"
bin/chicken object "$tmp/math.chh4" "$tmp/math.cho"
bin/chicken link "$tmp/app.cvm" "$tmp/main.cho" "$tmp/math.cho"
printf '%s\n' '-14 -1.5 ok 42' >"$tmp/expected"
seed/egg "$tmp/app.cvm" >"$tmp/vm"
bin/chicken-interpreter 9<"$tmp/app.cvm" >"$tmp/nested"
bin/chicken-native 3<seed/egg <"$tmp/app.cvm" >"$tmp/native"
chmod +x "$tmp/native"
"$tmp/native" >"$tmp/aot"
for run in vm nested aot; do cmp "$tmp/expected" "$tmp/$run"; done

# Re-link the original caller against changed definitions of the same arity.
for change in arg result second; do
    case "$change" in
        arg) sed 's/((int n)) int (return (+ n n))/((uint n)) int (return (as int n))/' ;;
        result) sed 's/((int n)) int (return (+ n n))/((int n)) float (return (as float n))/' ;;
        second) sed 's/(float x) (int y)/(float x) (uint y)/' ;;
    esac <"$tmp/math.chh" >"$tmp/$change.chh"
    bin/chicken object "$tmp/$change.chh" "$tmp/$change.cho"
    reject_types "$tmp/main.cho" "$tmp/$change.cho"
done

# Old modules retain the old ABI together. Neither crossing is implicit.
bin/chicken object examples/linked-main.chh "$tmp/plain-main.cho"
bin/chicken object examples/linked-math.chh "$tmp/plain-math.cho"
bin/chicken link "$tmp/plain.cvm" "$tmp/plain-main.cho" "$tmp/plain-math.cho"
[ "$(seed/egg "$tmp/plain.cvm")" = 42 ]
reject_types "$tmp/plain-main.cho" "$tmp/math.cho"
reject_types "$tmp/main.cho" "$tmp/plain-math.cho"

# Malformed signatures must fail even if a caller happens to agree, or if
# the export is unused. Public symbol 17 with one argument is 17*64 + 1.
cat >"$tmp/sig.feed" <<'FEED'
LABEL @1089
JMP after
LIT 1128813652
LIT 1
LIT 1
LABEL after
RET
FEED
bin/chicken object "$tmp/sig.feed" "$tmp/sig.cho"
for bad in '5s/LIT 1/LIT 0/' '5s/LIT 1/LIT 1001/' '4s/LIT 1/DUP/' '5d'; do
    sed "$bad" "$tmp/sig.feed" >"$tmp/bad.feed"
    bin/chicken object --force "$tmp/bad.feed" "$tmp/bad.cho"
    reject_types "$tmp/bad.cho"
done
# One CALL @1089 as the very last record. The following module's signature
# must not be mistaken for caller metadata, even though the bytes are adjacent.
printf 'CHO1\001\000\000\000\000\000\000\000\036\101\004\000\200' >"$tmp/end.cho"
reject_types "$tmp/end.cho" "$tmp/sig.cho"
printf '%s\n' 'PASS: typed CHO1 signatures, legacy separation, malformed metadata and VM/native/interpreter parity.'
