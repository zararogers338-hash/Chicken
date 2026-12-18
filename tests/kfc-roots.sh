#!/bin/sh
# Run from the release root. A single small program exercises all three engines.
set -eu
export LC_ALL=C
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' 0
trap 'exit 1' HUP INT TERM

cat >"$tmp/roots.chh" <<'HCL'
(typed)
(struct entry (string label) (ints data) (ch bird))
(struct nest (entry child) (strs names) (int count))

(fn state ()
    (print (live)) (putc 32)
    (print (freed)) (putc 32)
    (print (blocks)) (putc 10))

(fn collect () int
    (kfc)
    (return 0))

# A scalar matching the first chicken handle and integers resembling heap
# addresses are data. Neither local slots nor numeric elements are roots.
(fn scalars ()
    (let fake_ch 2049)
    (let fake_ptr 524289)
    (let fake_base 524293)
    (drop (hen))
    (drop (array int 3))
    (let values (array int 32))
    (let i 0)
    (while (< i (len values))
        (do (store values i (+ 524288 i)) (set i (+ i 1))))
    (store values 31 fake_ch)
    (kfc)
    (drop (call state))
    (print (= (at values 31) fake_ch)) (putc 32)
    (print (= (at values 1) fake_ptr)) (putc 32)
    (print (= (at values 5) fake_base)) (putc 10))

(fn keep_bird ((ch bird) (int ignored)) ch (return bird))
(fn keep_array ((ints data) (int ignored)) ints (return data))

# At the deepest collection all four frames still need their own array.
# Only the returned array escapes the recursion.
(fn descend ((int n)) ints
    (let saved (array int 1))
    (store saved 0 n)
    (if (= n 0)
        (do (kfc) (print (blocks)) (putc 10) (return saved))
        (do (let result (call descend (- n 1)))
            (store result 0 (+ (at result 0) (at saved 0)))
            (return result))))

(fn temps ()
    (let bird (call keep_bird (hen) (call collect)))
    (let data (call keep_array (array int 3) (call collect)))
    (kfc)
    (print (alive bird)) (putc 32)
    (print (len data)) (putc 32) (print (blocks)) (putc 10))

(fn recursion ()
    (let answer (call keep_array (call descend 3) (call collect)))
    (print (at answer 0)) (putc 32) (print (blocks)) (putc 10))

# Both record allocations are live before the last initializer runs.
# Constructor temporaries and the returned record must survive the call.
(fn make_nest () nest
    (return (new nest (new entry "nest" (array int 2) (hen))
                      (array string 2) (call collect))))

(fn records ()
    (let outer (call make_nest))
    (kfc)
    (print (blocks)) (putc 32)
    (print (alive (field (field outer child) bird))) (putc 10)
    (store (field (field outer child) data) (call collect) 23)
    (store (field outer names) 0 (field (field outer child) label))
    (put (field outer child) label "other")
    (kfc)
    (print (at (field outer names) 0)) (putc 32)
    (print (field (field outer child) label)) (putc 32)
    (print (at (field (field outer child) data) 0)) (putc 32)
    (print (blocks)) (putc 10)
    (store (field outer names) 0 (at (field outer names) 1))
    (kfc)
    (print (len (at (field outer names) 0))) (putc 32)
    (print (blocks)) (putc 10))

(fn graph ()
    (let (chs birds) (array ch 2))
    (store birds 0 (hen))
    (store birds 1 (cock))
    (let holder (new entry "root" (array int 1) (basket)))
    (kfc)
    (print (alive (at birds 0))) (putc 32)
    (print (alive (at birds 1))) (putc 32)
    (print (alive (field holder bird))) (putc 10)
    (drop (link (field holder bird) 0 false (at birds 0)))
    (drop (link (at birds 0) 0 false (field holder bird)))
    (drop (link (field holder bird) 1 true (at birds 1)))
    (store birds 0 none)
    (store birds 1 none)
    (kfc)
    (drop (call state))
    (print (alive (edge (field holder bird) 0))) (putc 32)
    (print (alive (edge (field holder bird) 1))) (putc 10)
    (put holder bird none)
    (kfc)
    (drop (call state)))

(fn repeated ()
    (let i 0)
    (let current (array int 1))
    (while (and (< i 3) (= (len (array int 1)) 1))
        (do (set current (array int 2))
            (store current 0 i)
            (set i (+ i 1))))
    (kfc)
    (print (at current 0)) (putc 32) (print (blocks)) (putc 10))

(fn main ()
    (let before (cycles))
    (drop (call scalars))
    (drop (call temps))
    (drop (call recursion))
    (drop (call records))
    (drop (call graph))
    (drop (call repeated))
    (kfc)
    (print (< before (cycles))) (putc 32)
    (print (live)) (putc 32) (print (blocks)) (putc 10))
HCL

cat >"$tmp/expected" <<'OUTPUT'
0 1 1
true true true
true 3 1
4
6 1
5 true
nest other 23 6
0 5
true true true
2 1 4
true false
0 2 4
2 1
true 0 0
OUTPUT

bin/chicken run "$tmp/roots.chh" >"$tmp/vm"
diff -u "$tmp/expected" "$tmp/vm"
bin/chicken build "$tmp/roots.chh" "$tmp/native"
"$tmp/native" >"$tmp/out"
diff -u "$tmp/expected" "$tmp/out"

# Exercise the canonical four-symbol surface through the nested VM.
bin/chicken format "$tmp/roots.chh" >"$tmp/roots.chh4"
bin/chicken-high-debug <"$tmp/roots.chh4" >"$tmp/full.feed"
cat view/aviary.feed >>"$tmp/full.feed"
bin/chicken-feed <"$tmp/full.feed" >"$tmp/core.ch"
bin/chickenc <"$tmp/core.ch" >"$tmp/core.cvm"
bin/chicken-interpreter 9<"$tmp/core.cvm" >"$tmp/nested"
diff -u "$tmp/expected" "$tmp/nested"
printf '%s\n' 'PASS: precise KFC roots, temporaries, recursion, records, handle arrays, edge strength and overwrite in VM/native/self.'
