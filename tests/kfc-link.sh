#!/bin/sh
# Heap ABI compatibility and roots across separately compiled HCL modules.
set -eu
cd "$(dirname "$0")/.."
export LC_ALL=C
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' 0
trap 'exit 1' HUP INT TERM

reject_mix() {
    cat "$@" >"$tmp/mixed"
    rc=0
    bin/chicken-link <"$tmp/mixed" >"$tmp/refused" 2>"$tmp/err" || rc=$?
    if [ "$rc" != 65 ] || [ -s "$tmp/refused" ] || ! cmp -s "$tmp/link5" "$tmp/err"; then
        printf 'FAIL: expected LINK 5, exit 65 and no output from %s, got status %s\n' "$*" "$rc" >&2
        cat "$tmp/err" >&2
        exit 1
    fi
}
printf 'LINK 5\n' >"$tmp/link5"

# Exercise actual CHO1 records without requiring an installed older compiler.
cat >"$tmp/old.feed" <<'FEED'
LIT 100000
STORE 0
LIT 524288
STORE 2
JMP entry
LABEL entry
LIT 12
PRINT
FEED
cat >"$tmp/new.feed" <<'FEED'
LIT 100000
STORE 0
LIT 524289
STORE 2
JMP entry
LIT 1262895922
LABEL entry
LIT 13
PRINT
FEED
# A standalone magic number or a similar setup without the marker is neutral.
printf 'LIT 1262895922\nDROP\n' >"$tmp/core.feed"
sed '/^LIT 1262895922$/d' "$tmp/new.feed" >"$tmp/near.feed"
for name in old new core near; do
    bin/chicken object "$tmp/$name.feed" "$tmp/$name.cho"
done
bin/chicken link "$tmp/old.cvm" "$tmp/old.cho" "$tmp/core.cho" "$tmp/near.cho" "$tmp/old.cho"
bin/chicken link "$tmp/new.cvm" "$tmp/new.cho" "$tmp/core.cho" "$tmp/new.cho"
[ "$(seed/egg "$tmp/old.cvm")" = 12 ]
[ "$(seed/egg "$tmp/new.cvm")" = 13 ]
reject_mix "$tmp/old.cho" "$tmp/core.cho" "$tmp/new.cho"
reject_mix "$tmp/new.cho" "$tmp/core.cho" "$tmp/old.cho"

# Only the second array crosses the call. The first array and string survive
# solely through the caller's frame. The discarded allocation must disappear.
cat >"$tmp/main.chh" <<'HCL'
(typed)
(extern first 17 (ints) int)
(fn main ()
    (let saved (array int 2))
    (store saved 0 71)
    (let label "kept")
    (let data (array int 1))
    (store data 0 17)
    (print (call first data)) (putc 32)
    (print (at saved 0)) (putc 32)
    (print label) (putc 32)
    (print (blocks)) (putc 10))
HCL
cat >"$tmp/lib.chh" <<'HCL'
(typed)
(lib)
(export inspect 17)
(fn inspect ((ints xs)) int
    (drop (array int 2))
    (kfc)
    (return (at xs 0)))
HCL
bin/chicken object "$tmp/main.chh" "$tmp/main.cho"
bin/chicken object "$tmp/lib.chh" "$tmp/lib.cho"
bin/chicken object examples/linked-math.chh "$tmp/untyped.cho"
reject_mix "$tmp/old.cho" "$tmp/lib.cho"
reject_mix "$tmp/main.cho" "$tmp/old.cho" "$tmp/lib.cho"
reject_mix "$tmp/untyped.cho" "$tmp/old.cho"

bin/chicken link "$tmp/app.cvm" "$tmp/main.cho" "$tmp/lib.cho"
printf '17 71 kept 3\n' >"$tmp/expected"
seed/egg "$tmp/app.cvm" >"$tmp/vm"
bin/chicken-interpreter 9<"$tmp/app.cvm" >"$tmp/nested"
bin/chicken-native 3<seed/egg <"$tmp/app.cvm" >"$tmp/native"
chmod +x "$tmp/native"
"$tmp/native" >"$tmp/aot"
for run in vm nested aot; do cmp "$tmp/expected" "$tmp/$run"; done
printf '%s\n' 'PASS: HCL heap ABI gate, neutral core records and KFC2 cross-module roots in VM/native/interpreter.'
