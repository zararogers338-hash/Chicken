#!/bin/sh
# Run from the project root. No rebuild or GUI libraries required.
set -eu
export LC_ALL=C
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' 0
trap 'exit 1' HUP INT TERM

fail() {
    printf 'FAIL: runtime errors: %s\n' "$*" >&2
    cat "$tmp/err" >&2
    exit 1
}

expect_status() {
    expected=$1
    shift
    rc=0
    "$@" >"$tmp/out" 2>"$tmp/err" || rc=$?
    [ "$rc" -eq "$expected" ] || fail "$* returned $rc, expected $expected"
    if [ "$expected" -ne 0 ] && [ -s "$tmp/out" ]; then
        fail "$* wrote unexpected stdout"
    fi
}

line() { grep -Fxq -- "$1" "$tmp/err" || fail "missing line: $1"; }

# CLI augments the exact diagnostic emitted by the compiled program.
src=examples/array-fault-high.chh
detail="'values' index 3 out of bounds (length 3)"
expect_status 70 bin/chicken run "$src"
line "$src:3:6: Chicken E0302 in main: $detail"
line '  3 |     (store values 3 255))'
line '    |      ^'
expect_status 70 bin/chicken run "${src}4"
line "${src}4:15:1: Chicken E0302 in main: $detail"

# Use the CLI's source-aware frontend also for the VM and self-interpreter.
printf 'Chicken E0302 at 3:6 in main: %s\n' "$detail" >"$tmp/expected"
bin/chicken-high-debug <"$src" >"$tmp/high.feed"
cat view/aviary.feed >>"$tmp/high.feed"
bin/chicken-feed <"$tmp/high.feed" >"$tmp/core.ch"
bin/chickenc <"$tmp/core.ch" >"$tmp/fault.cvm"
bin/chicken build "$src" "$tmp/native"
expect_status 70 seed/egg "$tmp/fault.cvm"
cmp "$tmp/expected" "$tmp/err"
expect_status 70 bin/chicken-interpreter 9<"$tmp/fault.cvm"
cmp "$tmp/expected" "$tmp/err"
expect_status 70 "$tmp/native"
cmp "$tmp/expected" "$tmp/err"

# Recover digits from interleaved ERR/trace bytes, omit VM helper frames,
# and keep the caller's call site even when its argument is a nested array.
src="$tmp/nested calls.chh"
cat >"$src" <<'HCL'
(fn fetch (items i)
    (return (at items i)))
(fn pass (values)
    (return (call fetch values 13)))
(fn main ()
    (drop (call pass (array 2))))
HCL
bin/chicken format "$src" >"$tmp/nested.chh4"
check_stack() {
    expect_status 70 bin/chicken trace "$1"
    line "Chicken E0302 at $2 in fetch: 'items' index 13 out of bounds (length 2)"
    grep -Fq -- "runtime fault near $1:$2 (PC " "$tmp/err" || fail 'fault position'
    printf '%s\n' 'HCL call stack:' "  at fetch ($1:$2)" "  at pass ($1:$3)" \
        "  at main ($1:$4)" >"$tmp/expected"
    sed -n '/^HCL call stack:/,$p' "$tmp/err" >"$tmp/stack"
    cmp "$tmp/expected" "$tmp/stack" || fail 'wrong stack or frame order'
}
check_stack "$src" 2:14 4:14 6:12
check_stack "$tmp/nested.chh4" 11:1 26:1 41:1

src="$tmp/source with spaces.chh"
body() { printf '(fn main ()\n    %s)\n' "$1" >"$src"; }
fault() {
    body "$1"
    expect_status 70 bin/chicken run "$src"
    line "$src:2:$2: Chicken $3 in main: $4"
}
fault '(print (/ 12 (- 1 1)))' 13 E0303 'division by zero'
fault '(print (% 1 0))' 13 E0304 'remainder by zero'
fault '(drop (array 524288))' 12 E0305 'array allocation exceeds heap capacity'
fault '(putc 256)' 6 E0306 'putc expects a byte (0..255)'

# A program can return 70 intentionally. Do not guess solely from its status.
body '(exit 70)'
expect_status 70 bin/chicken run "$src"
[ ! -s "$tmp/err" ] || fail 'run mislabeled explicit exit'
expect_status 70 bin/chicken trace "$src"
if grep -Eq 'fault|Chicken E|HCL call stack' "$tmp/err"; then
    fail 'trace mislabeled explicit exit'
fi

body '(print 9)'
expect_status 0 bin/chicken trace "$src"
printf 9 >"$tmp/expected"
cmp "$tmp/expected" "$tmp/out"
grep -Fq -- "$(printf '\t%s:2:12\tmain' "$src")" "$tmp/err" || fail 'missing HCL mapping'

body '(print missing)'
expect_status 65 bin/chicken check "$src"
line "$src:2:12: Chicken E0101: undefined variable 'missing'"
line '  2 |     (print missing))'
line '    |            ^'

printf '%s\n' 'PASS: HCL runtime diagnostics E0302-E0306, VM/native/nested parity, HCL stack and trace, explicit exit and CLI source excerpts.'
