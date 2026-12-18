#!/bin/sh
set -eu
export LC_ALL=C
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' 0
trap 'exit 1' HUP INT TERM
cat >"$tmp/read.kun" <<'KUN'
import std.string

fn integer(value: string, valid: bool) {
    let parsed = string.try_int(value)
    match parsed {
        Ok(n) => { if !valid || n != string.int(value) { exit(11) } }
        Err(e) => { if valid || len(e) == 0 { exit(12) } }
    }
}

fn decimal(value: string, valid: bool) {
    let parsed = string.try_float(value)
    match parsed {
        Ok(n) => { if !valid || n != string.float(value) { exit(13) } }
        Err(e) => { if valid || len(e) == 0 { exit(14) } }
    }
}

fn main() {
    integer("", false)
    integer("-", false)
    integer(" 2", false)
    integer("12x", false)
    integer("-9223372036854775809", false)
    integer("+009223372036854775808", false)
    integer("-9223372036854775808", true)
    integer("9223372036854775807", true)
    integer("+000000000000000000000000000042", true)
    integer("-0", true)
    decimal("", false)
    decimal("-.", false)
    decimal("1.2.3", false)
    decimal("1e+", false)
    decimal("2e3x", false)
    decimal("1e99999999999999999999999", false)
    decimal("1.0e290", false)
    decimal("1.0e-288", false)
    decimal("1000000000000000000", false)
    decimal("000123456789012345678", true)
    decimal("0.0e289", true)
    decimal("1e-288", true)
    decimal("12.", true)
    decimal("+.5E+2", true)
    decimal("-12.50e-1", true)
    println("recovered")
}
KUN
printf 'recovered\n' >"$tmp/expected"
check() {
    "$@" >"$tmp/out" 2>"$tmp/err" || { cat "$tmp/err" >&2; exit 1; }
    cmp "$tmp/expected" "$tmp/out"
    [ ! -s "$tmp/err" ] || { cat "$tmp/err" >&2; exit 1; }
}
check bin/kun run "$tmp/read.kun"
bin/kun build --checked "$tmp/read.kun" "$tmp/native"
check "$tmp/native"
printf '%s\n' 'PASS: string.try_int and string.try_float recover from invalid input and agree with existing conversions.'
