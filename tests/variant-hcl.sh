#!/bin/sh
# Typed record-backed variants, independent of Kun lowering.
set -eu
cd "$(dirname "$0")/.."
export LC_ALL=C
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' 0
trap 'exit 1' HUP INT TERM
cat >"$tmp/decl" <<'HCL'
(typed)
(struct item (int number) (string note))
(struct __g6 (int __ge5) (int __v0) (string __v1) (item __v2)
             (ints __v3) (ch __v4) (int __v5))
(struct __g9 (int __gopt) (__g6 __v0) (int __v1))
(struct __g12 (int __gres) (string __v0) (string __v1))
HCL
# An active reference at the end of a 63-field record tests the high mask bit.
{
    cat "$tmp/decl"
    awk 'BEGIN { printf "(struct __g62 (int __ge62)"
        for(i=0;i<61;i++) printf " (int __v%d)", i
        print " (string __v61))" }'
    cat <<'HCL'
(fn numbers () __g6
    (let xs (array int 1))
    (store xs 0 23)
    (return (vnew __g6 3 xs)))
(fn wrap ((int n)) __g9
    (return (vnew __g9 0 (vnew __g6 2 (new item n "note")))))
(fn main ()
    (gcstep 1)
    (drop (vnew __g6 0 99))
    (kfc)
    (let empty (vnew __g6 5))
    (let answer (vnew __g6 0 42))
    (let failure (vnew __g12 1 "oops"))
    (let nested (call wrap 7))
    (let values (call numbers))
    (let bird (vnew __g6 4 (hen)))
    (let wide (vnew __g62 61 "last"))
    (kfc)
    (print (field empty __ge5)) (putc 32)
    (print (field empty __v0)) (putc 32)
    (print (field empty __v5)) (putc 32)
    (print (field answer __v0)) (putc 32)
    (print (field failure __v1)) (putc 32)
    (let it (field (field nested __v0) __v2))
    (print (field it number)) (putc 32)
    (print (field it note)) (putc 32)
    (print (at (field values __v3) 0)) (putc 32)
    (print (alive (field bird __v4))) (putc 32)
    (print (alive (field empty __v4))) (putc 32)
    (print (field wide __v61)) (putc 10))
HCL
} >"$tmp/sample.chh"
printf '5 0 0 42 oops 7 note 23 true false last\n' >"$tmp/expected"
bin/chicken format "$tmp/sample.chh" >"$tmp/sample.chh4"
for ext in chh chh4; do
    src="$tmp/sample.$ext"
    bin/chicken-high <"$src" >"$tmp/$ext.feed"
    bin/chicken run --checked "$src" >"$tmp/vm"
    cmp "$tmp/expected" "$tmp/vm"
    bin/chicken build "$src" "$tmp/$ext.native"
    "$tmp/$ext.native" >"$tmp/aot"
    cmp "$tmp/expected" "$tmp/aot"
done
cmp "$tmp/chh.feed" "$tmp/chh4.feed"
cat "$tmp/chh4.feed" view/aviary.feed >"$tmp/full.feed"
bin/chicken-feed <"$tmp/full.feed" >"$tmp/core.ch"
bin/chickenc <"$tmp/core.ch" >"$tmp/sample.cvm"
bin/chicken-interpreter 9<"$tmp/sample.cvm" >"$tmp/guest"
cmp "$tmp/expected" "$tmp/guest"

reject() {
    cat "$tmp/decl" >"$tmp/bad.chh"
    if [ "$#" -gt 2 ]; then printf '%s\n' "$3" >>"$tmp/bad.chh"; fi
    printf '(fn main () (drop (vnew %s)))\n' "$2" >>"$tmp/bad.chh"
    bin/chicken-high-encode <"$tmp/bad.chh" >"$tmp/bad.chh4"
    for ext in chh chh4; do
        rc=0
        bin/chicken-high <"$tmp/bad.$ext" >/dev/null 2>"$tmp/err" || rc=$?
        if [ "$rc" != 65 ] || ! grep -Fq "Chicken $1 at " "$tmp/err"; then
            cat "$tmp/err" >&2
            printf 'FAIL: expected %s for (vnew %s) in %s\n' "$1" "$2" "$ext" >&2
            exit 1
        fi
    done
}
reject E0526 'item 0 "x"'
reject E0526 '__g4 0 1' '(struct __g4 (int ordinary) (int x))'
reject E0526 '__g5 0 1' '(struct __g5 (uint __gres) (int x))'
reject E0526 '__g7 0' '(struct __g7 (int __gopt))'
reject E0526 '__g1a 0' '(struct __g1a (int __gopt) (int x))'
reject E0527 '__g6'
reject E0527 '__g6 -1 42'
reject E0527 '__g6 0u 42'
reject E0527 '__g6 6 42'
reject E0527 '__g6 4294967295 42'
reject E0528 '__g6 1'
reject E0528 '__g6 0 1 2'
reject E0503 '__g6 1 42'
reject E0503 '__g6 3 (array float 1)'
reject E0503 '__g9 0 (new item 7 "note")'
printf '%s\n' 'PASS: HCL variant constructors, payload checks, KFC references and VM/native/self-interpreter parity.'
