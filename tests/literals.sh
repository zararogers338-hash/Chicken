#!/bin/sh
# Lexer/formatter contract only: no parser or program execution required.
set -eu
cd "$(dirname "$0")/.."
export LC_ALL=C
tmp=$(mktemp -d "${TMPDIR:-/tmp}/chicken-literals.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP
fail() { printf 'FAIL: literals: %s\n' "$*" >&2; exit 1; }
glyphs() {
    # Text substitutions work bytewise in the C locale.
    sed 's/0/🐓/g;s/1/🐔/g;s/2/🐤/g;s/3/🏀/g'
}
reject() {
    rc=0
    bin/chicken-high-encode <"$tmp/input" >/dev/null 2>"$tmp/err" || rc=$?
    [ "$rc" -eq 65 ] && grep -Fq "Chicken $1 at $2:" "$tmp/err" ||
        { cat "$tmp/err" >&2; fail "expected $1 at $2 for $3"; }
}

# Known binary64 encodings, signed extrema and full-width UInt payloads.
# The first two quaternary digits give the tag; the other 32 give the bits.
cat >"$tmp/cases" <<'CASES'
-1                    3033333333333333333333333333333333
42i                   3000000000000000000000000000000222
-42i                  3033333333333333333333333333333112
-9223372036854775808  3020000000000000000000000000000000
9223372036854775807i  3013333333333333333333333333333333
4294967296u           3200000000000000010000000000000000
18446744073709551615u 3233333333333333333333333333333333
-0.0                  3120000000000000000000000000000000
3.14                  3110000021013223201101322320110133
-0.5                  3123333200000000000000000000000000
3.141592653589793     3110000021020133231110101002310120
0.000000000000000001  3103300302130211313101310210032230
900719925474099.2     3110030021212121212121212121212122
CASES
awk '{print $1}' "$tmp/cases" >"$tmp/input"
awk '{print $2}' "$tmp/cases" | glyphs >"$tmp/golden"
bin/chicken-high-encode <"$tmp/input" >"$tmp/pure"
cmp "$tmp/golden" "$tmp/pure" || fail 'typed literal payload'
bin/chicken-high-encode <"$tmp/pure" >"$tmp/again"
cmp "$tmp/pure" "$tmp/again" || fail 'non-idempotent formatter'

# Preserve subtraction in operator position. A minus in operand position
# belongs to the immediately following digits, including a negative zero.
printf '%s\n' '(- 1 2) (- -1 -2) (print -0.0)' >"$tmp/input"
bin/chicken-high-encode <"$tmp/input" >"$tmp/spaced"
printf '%s\n' '(-1 2) (--1 -2) (print -0.0)# tail' >"$tmp/input"
bin/chicken-high-encode <"$tmp/input" >"$tmp/compact"
cmp "$tmp/spaced" "$tmp/compact" || fail 'minus and subtraction'
for n in 18446744073709551616u 999999999999999999999999u 9223372036854775808i \
         -9223372036854775809 -9223372036854775809i -1u 1i2 42uu 1.2.3 \
         0.1i .5 -.5 3. 1.5e2 900719925474099.3 0.0000000000000000001; do
    printf '(typed)\n(fn main () (print %s))\n' "$n" >"$tmp/input"
    reject E0501 2:20 "$n"
done
printf '4294967296\n' >"$tmp/input"
reject E0301 1:1 'unsuffixed u32 overflow'
printf '(print -3.5) (print 1uu)\n' >"$tmp/input"
reject E0501 1:21 'column after a signed decimal'

# Malformed tag/width uses E0011, a well-formed nonfinite Float64 uses E0501.
for payload in 3113333300000000000000000000000000 3133333300000000000000000000000000 3113333320000000000000000000000000; do
    printf '%s\n' "$payload" | glyphs >"$tmp/input"
    reject E0501 1:1 'nonfinite Float64'
done
for payload in 33 300 32000000000000000000000000000000000; do
    printf '%s\n' "$payload" | glyphs >"$tmp/input"
    reject E0011 1:1 'invalid wide glyph token'
done
printf '%s\n' 'PASS: wide literal bit patterns, canonical roundtrip, signed subtraction, lexical ranges and locations.'
