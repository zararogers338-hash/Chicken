#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export LC_ALL=C
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
fail() { cat "$tmp/log" >&2; printf 'FAIL: %s\n' "$*" >&2; exit 1; }
reject() {
    rc=0
    bin/chicken "$1" "$tmp/$2" >"$tmp/out" 2>"$tmp/log" || rc=$?
    [ "$rc" = "$3" ] && [ ! -s "$tmp/out" ] && grep -Fq "$4" "$tmp/log" || fail "$2: $4"
}
feed() {
    printf '# first\n\n  LABEL start\n    LIT 3\n  LIT 0\n  %s\n' "$1" >"$tmp/test.feed"
    reject check test.feed 65 "test.feed:6:$2"
}
feed 'UNKNOWN' '3: Chicken E0401'
feed 'LIT' '6: Chicken E0402'
feed 'LIT 4294967296' '7: Chicken E0403'
feed 'CALL @8192' '9: Chicken E0404'
feed 'JMP' '6: Chicken E0405'
feed 'LIT 1 x' '9: Chicken E0407'
printf '# hello\n  BEGIN\nBEGIN\nEND\n# still open\n' >"$tmp/test.feed"
reject check test.feed 65 'test.feed:2:3: CHICKEN error 4 (BEGIN without END)'
feed 'JMP missing' '3: CHICKEN error 9 (undefined label)'
printf '# comment\nLABEL a\nLIT 1\nLIT 0\n  DIV\n' >"$tmp/test.feed"
reject trace test.feed 70 'test.feed:5:3 (PC 2)'
printf '🐓🐓\n🐔🐤\n' >"$tmp/loop.ch"
reject check loop.ch 65 'CHICKEN error 4 at'
printf '(fn main () (print 4294967296))\n' >"$tmp/test.chh"
reject format test.chh 65 'test.chh:1:20: Chicken E0301'
printf '%s\n' 'PASS: core glyph diagnostics, feed operand locations, comment/label-aware trace and HCL format errors.'
