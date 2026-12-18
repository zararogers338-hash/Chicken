#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
# The child answers a request over loopback. It exits before its parent reports.
test "$(timeout 20 bin/kun run --checked examples/bird-service.kun -- 信天翁)" = '信天翁：5 只'
test "$(timeout 15 bin/bird-service 游隼)" = '游隼：5 只'
test "$(timeout 15 bin/bird-service 绿头鸭)" = '绿头鸭：没有有效数量'
test "$(timeout 15 bin/bird-service 白鹭)" = '白鹭：没有有效数量'
test "$(timeout 15 bin/bird-service 乌鸫)" = '乌鸫：没有这个鸟种'
# A UTF-8 code point straddles the demo's 64-byte receive boundary.
query=$(printf '%063d鹤' 0)
printf '鸟种,数量\n%s,0\n' "$query" >"$tmp/new observations.csv"
test "$(timeout 15 bin/bird-service "$query" "$tmp/new observations.csv")" = "$query：0 只"
if timeout 10 bin/bird-service 鹤 "$tmp/missing" >"$tmp/error"; then exit 1; else test "$?" = 2; fi
grep -q '读取失败' "$tmp/error"
cat >"$tmp/combined.kun" <<'KUN'
import std.string
import std.os
import std.fs
import std.net
import std.task
import std.csv
fn main() {
    let r: Result<string, string> = os.cwd()
    let a: Result<int, string> = fs.size("examples/survey.csv")
    let b: Result<int, string> = string.try_int("42")
    let f: Result<float, string> = string.try_float("0.5")
    match a {
        Ok(n) => { if n < 1 { exit(3) } }
        Err(_) => exit(4)
    }
    println(os.argc())
}
KUN
test "$(bin/kun run "$tmp/combined.kun" -- one two)" = 2
bin/kun std fs net os string task os >"$tmp/all.chh"
printf '(fn main () (print (call os_argc)) (putc 10))\n' >>"$tmp/all.chh"
test "$(bin/chicken run "$tmp/all.chh" -- one)" = 1
printf '%s\n' 'PASS: six-module query service, shared Result records, split UTF-8, independent CSV input, human and HCL surfaces.'
