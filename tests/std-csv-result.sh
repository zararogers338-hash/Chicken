#!/bin/sh
# No user-level diagnostics or early exit on malformed CSV. Both wrappers
# must let the same program recover and read valid input afterwards.
set -eu
export LC_ALL=C
kun="$PWD/bin/kun"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' 0
trap 'exit 1' HUP INT TERM
cd "$tmp"

cat >recover.kun <<'KUN'
import std.csv

fn reject_text(value: string, reason: string) {
    let result = csv.try_parse(value)
    kfc()
    match result {
        Ok(t) => { exit(11) }
        Err(e) => { if e != reason { exit(12) } }
    }
}

fn reject_file(path: string, reason: string) {
    let result = csv.try_read(path)
    match result {
        Ok(t) => { exit(13) }
        Err(e) => { if e != reason { exit(14) } }
    }
}

fn accept_file() {
    let parsed = csv.try_read("correct data.csv")
    kfc()
    match parsed {
        Ok(t) => {
            if t.rows != 2 || t.cols != 2 { exit(15) }
            if csv.get(t, 0, 0) != "name" { exit(16) }
            if csv.get(t, 1, 0) != "小鸡" { exit(17) }
            if csv.get(t, 1, 1) != "a,\"b\"\r\nc" { exit(18) }
            println(csv.get(t, 1, 0))
        }
        Err(e) => { exit(19) }
    }
}

fn accept_text() {
    let parsed = csv.try_parse("a,b,c\n,2,")
    kfc()
    match parsed {
        Ok(t) => {
            if t.rows != 2 || t.cols != 3 { exit(20) }
            if csv.get(t, 1, 2) != "" { exit(21) }
            println(csv.get(t, 1, 1))
        }
        Err(e) => { exit(22) }
    }
}

fn main() {
    reject_file("missing.csv", "cannot open file")
    reject_file(".", "read failed")
    reject_file("invalid.csv", "invalid UTF-8")
    reject_file("truncated.csv", "unterminated quoted field")
    reject_text("x,y\n1", "too few fields")
    reject_text("x\n1,2\n", "too many fields")
    reject_text("a\"b", "quote in unquoted field")
    reject_text("\"a\"b", "text after closing quote")
    reject_text("x\r", "expected LF after CR")
    let malformed = array(byte, 2)
    malformed[0] = byte(239)
    malformed[1] = byte(187)
    reject_text(freeze(malformed, 2), "invalid UTF-8")
    let i = 0
    while i < 48 {
        reject_file("ragged.csv", "too few fields")
        i = i + 1
    }
    kfc()
    reject_file("oversized.csv", "byte limit exceeded")
    kfc()
    reject_file("payload.csv", "byte limit exceeded")
    kfc()
    reject_file("fields.csv", "field count limit exceeded")
    kfc()
    accept_text()
    accept_file()
    println("recovered")
}
KUN

printf '\357\273\277name,note\r\n小鸡,"a,""b""\r\nc"' >"correct data.csv"
printf 'x,y\n1\n' >ragged.csv
printf 'a,\355\240\200\n' >invalid.csv
printf '"%04098d' 0 >truncated.csv
printf '%065537d' 0 >oversized.csv
printf '%065536d,%065536d,x\n' 0 0 >payload.csv
awk 'BEGIN { for (i=0;i<16384;i++) printf "," }' >fields.csv
printf '2\n小鸡\nrecovered\n' >expected

run_case() {
    rc=0
    "$@" >out 2>err || rc=$?
    if [ "$rc" -ne 0 ] || [ -s err ] || ! cmp -s expected out; then
        printf 'FAIL: CSV Result recovery: %s returned %s\n' "$*" "$rc" >&2
        cat err out >&2
        exit 1
    fi
}

run_case "$kun" run recover.kun
"$kun" build --checked recover.kun ./recover
# Fewer descriptors than failed opens. A leak would turn a later, ordinary
# parse failure into a missing-file error, or prevent the final valid read.
(ulimit -n 32; run_case ./recover)
printf '%s\n' 'PASS: CSV Result success, error recovery, malformed UTF-8/quotes/widths, limits and descriptor cleanup.'
