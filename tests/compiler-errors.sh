#!/bin/sh
# HCL error contracts, including the token coordinates of canonical .chh4 input.
# Run from the project root. Definite assignment is tested separately.
set -eu
export LC_ALL=C
tmp=$(mktemp -d)
cleanup() {
    rm -f "$tmp/source" "$tmp/pure" "$tmp/err" "$tmp/expected" "$tmp/readable.feed" "$tmp/pure.feed"
    rmdir "$tmp"
}
trap cleanup 0
trap 'exit 1' HUP INT TERM

fail() {
    printf 'FAIL: %s\n' "$*" >&2
    cat "$tmp/err" >&2
    exit 1
}

want_error() {
    printf 'Chicken %s at %s: %s\n' "$2" "$3" "$4" >"$tmp/expected"
    rc=0
    bin/chicken-high <"$tmp/$1" >/dev/null 2>"$tmp/err" || rc=$?
    [ "$rc" = 65 ] || fail "$1 $2 at $3 returned $rc"
    cmp -s "$tmp/expected" "$tmp/err" || fail "$1 $2 at $3 expected $4"
}

# Arguments: code, readable position, canonical position, message, program.
# '-' marks a lexical failure with no canonical encoding.
reject() {
    printf '%s\n' "$5" >"$tmp/source"
    want_error source "$1" "$2" "$4"
    if [ "$3" != - ]; then
        bin/chicken-high-encode <"$tmp/source" >"$tmp/pure"
        want_error pure "$1" "$3" "$4"
    fi
}

accept() {
    printf '%s\n' "$1" >"$tmp/source"
    bin/chicken-high-encode <"$tmp/source" >"$tmp/pure"
    bin/chicken-high <"$tmp/source" >"$tmp/readable.feed" 2>"$tmp/err" || fail 'valid readable HCL'
    [ ! -s "$tmp/err" ] && [ -s "$tmp/readable.feed" ] || fail 'unexpected readable output'
    bin/chicken-high <"$tmp/pure" >"$tmp/pure.feed" 2>"$tmp/err" || fail 'valid canonical HCL'
    [ ! -s "$tmp/err" ] || fail 'unexpected canonical diagnostic'
    cmp "$tmp/readable.feed" "$tmp/pure.feed"
}

reject E0001 1:20 - 'unexpected character' '(fn main () (print @))'
reject E0002 1:1 1:1 "expected '('" 'fn main ()'
reject E0003 2:1 10:1 "expected ')'" '(fn main () (print 1)'
reject E0004 1:18 8:1 'expected identifier' '(fn main () (let 22 3))'
reject E0005 1:20 8:1 'expected expression' '(fn main () (print ))'
reject E0006 1:14 7:1 "unknown statement 'pritn'" '(fn main () (pritn 1))'
reject E0007 1:21 9:1 "unknown expression 'unknown'" '(fn main () (print (unknown 1)))'
reject E0008 1:2 2:1 "expected fn, lib, extern or export, got 'widget'" '(widget main ())'
reject E0009 1:19 - 'unterminated string literal' '(fn main () (text "oops))'
reject E0009 1:19 - 'invalid string escape' '(fn main () (text "bad\x"))'
reject E0010 1:18 - 'identifier must contain 1..24 bytes' '(fn main () (let abcdefghijklmnopqrstuvwxy 1))'
reject E0011 2:1 - 'invalid or mixed four-glyph token' '🐓🐓
(fn main ())'
reject E0012 1026:5 6150:1 'identifier table full (1024 names)' \
    "$(awk 'BEGIN { print "(lib)"; for (i=0; i<1025; i++) printf "(fn n%d ())\n", i }')"

# Columns are one-based byte offsets, even following a multibyte string.
reject E0101 1:20 8:1 "undefined variable 'missing'" '(fn main () (print missing))'
reject E0101 1:18 8:1 "undefined variable 'x'" '(fn main () (set x 9))'
reject E0101 1:33 12:1 "undefined variable 'missing'" '(fn main () (text "鸡") (print missing))'
reject E0103 2:7 13:1 "duplicate local 'x'" '(fn main () (let x 1)
 (let x 2))'
reject E0103 1:10 6:1 "duplicate local 'a'" '(fn f (a a))
(fn main ())'
reject E0104 1:764 323:1 "function exceeds 63 parameters and locals at 'n63'" \
    "$(awk 'BEGIN { printf "(fn main ()"; for (i=0; i<64; i++) printf " (let n%d 1)", i; print ")" }')"

# Point at the offending use, not the definition, a later token or another call.
reject E0201 1:26 10:1 "undefined function 'absent'" '(fn main () (print (call absent 1)))'
reject E0202 1:26 10:1 "function 'twice' expected 1 argument(s), got 2" \
    '(fn main () (print (call twice 1 2)))
(fn twice (x) (return (+ x x)))'
reject E0202 2:15 18:1 "function 'twice' expected 1 argument(s), got 2" \
    '(fn main () (print (call twice 1))
 (print (call twice 1 2)))
(fn twice (x) (return (+ x x)))'
reject E0202 1:38 13:1 "function 'inner' expected 1 argument(s), got 2" \
    '(fn main () (print (call outer (call inner 1 2) 3)))
(fn outer (x y) (return (+ x y)))
(fn inner (x) (return x))'
reject E0202 1:26 10:1 "function 'outer' expected 1 argument(s), got 2" \
    '(fn main () (print (call outer (call inner 1) 3)))
(fn outer (x) (return x))
(fn inner (x) (return x))'
reject E0202 2:26 16:1 "function 'f' expected 0 argument(s), got 1" \
    '(extern f 1 0)
(fn main () (print (call f 1)))'
reject E0203 2:5 9:1 "duplicate function 'main'" '(fn main ())
(fn main ())'
reject E0204 2:1 7:1 "missing entry function 'main'" '(fn other ())'
reject E0205 1:5 3:1 "entry function 'main' expected 0 argument(s), got 1" '(fn main (arg) (print arg))'
reject E0206 2:9 6:1 "exported function 'f' is not defined" '(lib)
(export f 17)
(fn other ())'
reject E0207 1:18 7:1 'expected public symbol number in 0..127' '(lib) (export xy 128) (fn xy ())'
reject E0301 1:20 - 'integer literal out of range (0..4294967295)' '(fn main () (print 4294967296))'

accept '(fn main () (print 4294967295))'
accept '(fn main () (print (call outer (call inner 1) 3)) (print (call inner 2)))
(fn outer (x y) (return (+ x y)))
(fn inner (x) (return x))'
accept '(lib) (export xy 127) (fn xy ())'
printf '%s\n' 'PASS: HCL compiler diagnostics, exact token positions, nested calls and canonical source parity.'
