#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export LC_ALL=C
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' 0
trap 'exit 1' INT TERM HUP
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
cli=bin/chicken
both() {
    "$cli" run "$1" >"$tmp/direct"
    "$cli" build --force "$1" "$tmp/app"
    "$tmp/app" >"$tmp/native"
    cmp "$tmp/direct" "$tmp/native"
    diff -u "$tmp/expected" "$tmp/direct"
}
nested() {
    bin/chicken-high-debug <"$1" >"$tmp/test.feed"
    cat view/aviary.feed >>"$tmp/test.feed"
    bin/chicken-feed <"$tmp/test.feed" >"$tmp/test.ch"
    bin/chickenc <"$tmp/test.ch" >"$tmp/test.cvm"
    bin/chicken-interpreter 9<"$tmp/test.cvm" >"$tmp/nested"
    diff -u "$tmp/expected" "$tmp/nested"
}
for n in kfc-high kfc-stress; do
    "$cli" format "examples/$n.chh" >"$tmp/out.chh4"
    cmp "$tmp/out.chh4" "examples/$n.chh4"
done
printf 'KFC 2.0\ntrue 3 3\n0 3 3\n' >"$tmp/expected"
both examples/kfc-high.chh
nested examples/kfc-high.chh4
printf '195 195 19502 6202 99838\n73 99999 2 46 100000\n' >"$tmp/expected"
both examples/kfc-stress.chh4
printf '%s\n' 'PASS: 100,000 replacement arrays with 195 automatic collections, 19,502 peak cells, zero-filled reuse, VM/native agreement.'

# Need a collection before the allocation budget expires. The final large
# allocation is possible only if adjacent holes are coalesced. A short tail
# fits another block: no new arena space may be needed.
cat >"$tmp/fragment.chh" <<'HCL'
(typed)
(fn main ()
    (gcstep 1000000)
    (drop (array int 150000))
    (drop (array int 150000))
    (let guard (array int 200000))
    (store guard 199999 41)
    (let a (array int 250000))
    (let b (array int 50000))
    (print (autos)) (putc 32)
    (print (len b)) (putc 32)
    (print (at guard 199999)) (putc 32)
    (print (at a 150000)) (putc 32)
    (print (arena)) (putc 10))
HCL
printf '1 50000 41 0 500018\n' >"$tmp/expected"
both "$tmp/fragment.chh"
# Unreachable objects during a function call and forced collections during
# every resize. Shrink, grow and zero length must not modify an old alias.
cat >"$tmp/resize.chh" <<'HCL'
(typed)
(fn make () ints
    (let a (array int 3))
    (store a 1 29)
    (return a))
(fn main ()
    (gcstep 1)
    (let a (array string 2))
    (store a 1 "ok")
    (let b (resize a 4))
    (store a 1 "old")
    (kfc)
    (print (at b 1)) (putc 32)
    (print (len (at b 2))) (putc 32)
    (let c (resize (call make) 2))
    (print (at c 1)) (putc 32)
    (set c (resize c 0))
    (print (len c)) (putc 32)
    (let empty (resize c 32))
    (print (at empty 1)) (putc 32)
    (let x (array ch 1))
    (store x 0 (cock))
    (set x (resize x 5))
    (kfc)
    (print (alive (at x 0))) (putc 32)
    (print (= none (at x 4))) (putc 10))
HCL
printf 'ok 0 29 0 0 true true\n' >"$tmp/expected"
both "$tmp/resize.chh"
nested "$tmp/resize.chh"

# An automatic collection must occur before the Chicken pool fills, even if
# the caller chooses an unusually high heap budget.
cat >"$tmp/chickens.chh" <<'HCL'
(typed)
(struct box (ch keep))
(fn main ()
    (gcstep 1000000)
    (let first (new box (hen)))
    (let i 0)
    (while (< i 4096)
        (do (if (alive (hen)) (do) (exit 2)) (set i (+ i 1))))
    (print (alive (field first keep))) (putc 32)
    (print (< 0 (autos))) (putc 32)
    (kfc)
    (print (live)) (putc 10))
HCL
printf 'true true 1\n' >"$tmp/expected"
both "$tmp/chickens.chh"

# Legacy arrays can contain pointer cycles. No annotation should be needed.
cat >"$tmp/legacy.chh" <<'HCL'
(fn leave ()
    (let a (array 2))
    (let b (array 2))
    (store a 0 b)
    (store b 0 a)
    (store b 1 (hen))
    (kfc)
    (print (alive (at (at a 0) 1))) (putc 32)
    (print (blocks)) (putc 32))
(fn main ()
    (drop (call leave))
    (kfc)
    (print (blocks)) (putc 32)
    (print (live)) (putc 32)
    (print (arena)) (putc 10))
HCL
printf '1 2 0 0 0\n' >"$tmp/expected"
both "$tmp/legacy.chh"
nested "$tmp/legacy.chh"
# True exhaustion cannot be solved by collecting: both arrays remain live.
for rule in 'E0305|(let a (array int 300000)) (let b (array int 300000)) (print (len a))' \
            'E0316|(gcstep -1)' 'E0305|(drop (resize (array int 2) 524288))'; do
    code=${rule%%|*}
    printf '(typed)\n(fn main () %s)\n' "${rule#*|}" >"$tmp/bad.chh"
    rc=0
    "$cli" run "$tmp/bad.chh" >"$tmp/out" 2>"$tmp/err" || rc=$?
    [ "$rc" -eq 70 ] && [ ! -s "$tmp/out" ] && grep -Fq "$code" "$tmp/err" ||
        fail "$code expected on allocation failure"
done
printf '%s\n' 'PASS: automatic slot pressure, dynamic resize, split/coalesce, tail trimming, live-set exhaustion and untyped cycles.'

# Force both 63-bit masks to use high words, including frame slot 63.
fields= args= locals=
i=0
while [ "$i" -lt 61 ]; do
    fields="$fields (int p$i)"
    args="$args 0"
    locals="$locals (let n$i 0)"
    i=$((i+1))
done
cat >"$tmp/wide.chh" <<HCL
(typed)
(struct wide $fields (ch bird) (ints data))
(fn main ()
    $locals
    (let v (new wide $args (hen) (array int 3)))
    (let last (array int 3))
    (store last 2 78)
    (store (field v data) 0 49)
    (kfc)
    (print (alive (field v bird))) (putc 32)
    (print (at (field v data) 0)) (putc 32)
    (print (at last 2)) (putc 10))
HCL
printf 'true 49 78\n' >"$tmp/expected"
both "$tmp/wide.chh"

# Repeat on a native executable without adding memory; the peak stays flat.
sed 's/< i 100000)/< i 1000000)/' examples/kfc-stress.chh >"$tmp/million.chh"
"$cli" build "$tmp/million.chh" "$tmp/million"
"$tmp/million" >"$tmp/out"
printf '1953 1953 19502 2554 999934\n73 999999 2 46 1000000\n' >"$tmp/expected"
diff -u "$tmp/expected" "$tmp/out"
printf '%s\n' 'PASS: high frame/field mask bits; 1,000,000 replacements, 1,953 automatic collections, peak still 19,502 cells.'
