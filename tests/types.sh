#!/bin/sh
# Successful typed HCL programs, including the canonical four-glyph path.
set -eu
cd "$(dirname "$0")/.."
export LC_ALL=C
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' 0
trap 'exit 1' HUP INT TERM

cat >"$tmp/types.chh" <<'HCL'
(typed)
(struct point (int x) (float y))
(fn main ()
    (let (int n) -7)
    (print (/ n 2)) (putc 32) (print (% n 2)) (putc 10)
    (print -9223372036854775808) (putc 32)
    (print 9223372036854775807i) (putc 32)
    (print 18446744073709551615u) (putc 10)
    (let (uint count) 12u)
    (print (+ count 30u)) (putc 32)
    (print (as int -3.75)) (putc 32)
    (print (as uint 3.75)) (putc 32)
    (print (/ (as float n) (as float 2u))) (putc 10)
    (print (call fact 6)) (putc 10)

    # A skipped call would print an extra exclamation mark if evaluated.
    (print (and false (call noisy))) (putc 32)
    (print (or true (call noisy))) (putc 32)
    (print (and (not false) (or false (< -1 0)))) (putc 10)

    (let (point p) (new point -2 0.5))
    (print (field p x)) (putc 32)
    (put p x 4)
    (print (call scale p)) (putc 10)

    (let (ints a) (array int 3))
    (store a 0 42)
    (store a 1 -4)
    (store a 2 7)
    (print (call sum a)) (putc 10)
    (let (uints u) (array uint 1))
    (let (floats f) (array float 1))
    (let (bools flags) (array bool 1))
    (let (bytes data) (array byte 1))
    (let (strs names) (array string 1))
    (store u 0 8u)
    (store f 0 (+ 0.25 0.5))
    (store flags 0 (< (at f 0) 1.0))
    (store data 0 (as byte 65))
    (store names 0 "鸡egg")
    (print (at u 0)) (putc 32)
    (print (at f 0)) (putc 32)
    (print (at flags 0)) (putc 32)
    (putc (at data 0)) (putc 10)
    (let (string name) (at names 0))
    (print name) (putc 32)
    (print (len name)) (putc 32)
    (print (= name "鸡egg")) (putc 32)
    (print (= "a\0x" "a\0y")) (putc 10))

(fn fact ((int n)) int
    (if (< n 2)
        (return 1)
        (return (* n (call fact (- n 1))))))

(fn noisy () bool
    (putc 33)
    (return true))

(fn scale ((point p)) float
    (return (* (as float (field p x)) (field p y))))

(fn sum ((ints values)) int
    (let i 0)
    (let total 0)
    (while (< i (len values))
        (do (set total (+ total (at values i)))
            (set i (+ i 1))))
    (return total))
HCL

cat >"$tmp/expected" <<'OUTPUT'
-3 -1
-9223372036854775808 9223372036854775807 18446744073709551615
42 -3 3 -3.5
720
false true true
-2 2.0
45
8 0.75 true A
鸡egg 6 true false
OUTPUT

# Canonical formatting is idempotent. Non-debug lowering is independent of
# physical token positions, so both surfaces must produce identical code.
bin/chicken format "$tmp/types.chh" >"$tmp/types.chh4"
bin/chicken format "$tmp/types.chh4" >"$tmp/again.chh4"
cmp "$tmp/types.chh4" "$tmp/again.chh4"
for ext in chh chh4; do
    source_file="$tmp/types.$ext"
    bin/chicken check "$source_file" >/dev/null
    bin/chicken-high <"$source_file" >"$tmp/$ext.feed"
    bin/chicken run "$source_file" >"$tmp/$ext.vm"
    cmp "$tmp/expected" "$tmp/$ext.vm"
    bin/chicken build "$source_file" "$tmp/$ext.native"
    "$tmp/$ext.native" >"$tmp/$ext.out"
    cmp "$tmp/expected" "$tmp/$ext.out"
done
cmp "$tmp/chh.feed" "$tmp/chh4.feed"

cat "$tmp/chh.feed" view/aviary.feed >"$tmp/full.feed"
bin/chicken-feed <"$tmp/full.feed" >"$tmp/core.ch"
bin/chickenc <"$tmp/core.ch" >"$tmp/core.cvm"
seed/egg "$tmp/core.cvm" >"$tmp/direct"
bin/chicken-interpreter 9<"$tmp/core.cvm" >"$tmp/nested"
cmp "$tmp/expected" "$tmp/direct"
cmp "$tmp/expected" "$tmp/nested"

# Recursive IMUL and the struct-using FMUL must trace back to HCL functions.
bin/chicken trace "$tmp/types.chh" >"$tmp/traced" 2>"$tmp/trace"
cmp "$tmp/expected" "$tmp/traced"
awk -F '\t' '
    $5 ~ /types[.]chh:[0-9]+:[0-9]+$/ {
        if ($2 == 64 && $6 == "fact") signed++
        if ($2 == 71 && $6 == "scale") floating++
    }
    END { if (signed != 5 || floating != 1) exit 1 }
' "$tmp/trace"
printf '%s\n' 'PASS: typed HCL scalars, conversions, records, six array types, strings, short-circuit logic, recursion and trace in VM/native/self.'
