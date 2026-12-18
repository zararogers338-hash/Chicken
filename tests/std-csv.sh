#!/bin/sh
# One executable for all failure fixtures. The VM also checks the public API.
set -eu
export LC_ALL=C
kun="$PWD/bin/kun"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' 0
trap 'exit 1' HUP INT TERM
cd "$tmp"

cat >table.kun <<'KUN'
import std.csv

fn main() {
    let cmd = read()
    if cmd == 114u {
        let src = csv.read("source.csv")
        csv.write("target.csv", src)
        return
    }
    if cmd == 103u {
        let small = csv.parse("a,b\nc,d")
        println(csv.get(small, 0, 2))
        return
    }
    if cmd == 119u {
        let wrong = csv.parse("a,b")
        wrong.cols = 3
        csv.write("wrong.csv", wrong)
        return
    }
    let t = csv.read("input file.csv")
    if t.rows != 3 || t.cols != 4 || len(t.data) != 12 { exit(11) }
    if csv.get(t, 0, 0) != "名字" || t.data[1] != "文" { exit(12) }
    if csv.get(t, 1, 0) != "鸡,🐓" || csv.get(t, 1, 1) != "a\"b" { exit(13) }
    if csv.get(t, 1, 2) != "x\r\ny" || csv.get(t, 1, 3) != "" { exit(14) }
    if csv.get(t, 2, 0) != "" || csv.get(t, 2, 1) != "  " { exit(15) }
    if csv.get(t, 2, 2) != "l\nf" || csv.get(t, 2, 3) != "" { exit(16) }
    let blank = csv.parse("")
    if blank.rows != 0 || blank.cols != 0 || len(blank.data) != 0 { exit(17) }
    let inline = csv.parse("a,\"\",b\n,2,")
    if inline.rows != 2 || csv.get(inline, 1, 2) != "" { exit(18) }
    csv.write("out.csv", t)
    let again = csv.read("out.csv")
    if again.rows != t.rows || again.cols != t.cols { exit(19) }
    kfc()
    let i = 0
    while i < len(t.data) {
        if t.data[i] != again.data[i] { exit(20) }
        i = i + 1
    }
    println("ok")
}
KUN

printf '\357\273\277名字,文,notes,end\r\n"鸡,🐓","a""b","x\r\ny",\n,  ,"l\nf",' >'input file.csv'
printf '"名字","文","notes","end"\r\n"鸡,🐓","a""b","x\r\ny",""\r\n"","  ","l\nf",""\r\n' >canonical
printf 'ok\n' >expected
"$kun" run table.kun </dev/null >out
cmp expected out
cmp canonical out.csv
"$kun" build table.kun ./table
mkdir native
cp 'input file.csv' native/
(cd native && ../table </dev/null >out)
cmp expected native/out
cmp canonical native/out.csv

fail() { printf 'FAIL: CSV: %s\n' "$*" >&2; cat err >&2; exit 1; }
reject() {
    rc=0
    printf '%s' "$1" | ./table >out 2>err || rc=$?
    [ "$rc" -eq "$2" ] || fail "expected $2, got $rc for $3"
    [ ! -s out ] || fail 'error printed to stdout'
    grep -Fq "$3" err || fail "missing $3"
}
reject g 65 'index out of range'
reject w 65 'invalid table shape'
[ ! -e wrong.csv ] || fail 'created file before validation'
reject r 66 'cannot open'
printf 'a,b\r\nc\n' >source.csv
reject r 65 'record 2, field 2: too few fields'
printf 'a,b\nc,d,e' >source.csv
reject r 65 'record 2, field 3: too many fields'
printf '"abc' >source.csv
reject r 65 'unterminated quoted field'
printf 'a"b' >source.csv
reject r 65 'quote in unquoted field'
printf '"a"b' >source.csv
reject r 65 'text after closing quote'
printf 'x\ry' >source.csv
reject r 65 'expected LF after CR'
for bad in '\357\273' '\300\257' '\355\240\200' '\364\220\200\200'; do
    printf '%b' "$bad" >source.csv
    reject r 65 'invalid UTF-8'
done
[ ! -e target.csv ] || fail 'created file after malformed input'

# The doubled quote straddles the 4096-byte read boundary. A second record
# forces the string array to grow and checks UTF-8 and the final newline.
{
    printf '"%04094d""鸡"' 0
    i=1
    while [ "$i" -lt 17 ]; do printf ',""'; i=$((i + 1)); done
    printf '\r\n"more"'
    i=1
    while [ "$i" -lt 17 ]; do printf ',""'; i=$((i + 1)); done
    printf '\r\n'
} >source.csv
printf r | ./table
cmp source.csv target.csv
cp target.csv saved
printf 'replacement' >source.csv
reject r 73 'cannot create'
cmp saved target.csv
printf '%s\n' 'PASS: CSV UTF-8 and BOM, quoted multiline fields, streaming boundaries, strict errors, round trip and exclusive creation.'
