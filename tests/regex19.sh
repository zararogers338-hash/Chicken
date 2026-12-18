#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
cat >"$tmp/test.kun" <<'KUN'
import std.regex
fn number(r: Result<int, string>) -> int {
    match r { Ok(n) => return n, Err(e) => { println(e); exit(71) } }
    return 0
}
fn text_value(r: Result<string, string>) -> string {
    match r { Ok(t) => return t, Err(e) => { println(e); exit(72) } }
    return ""
}
fn bad(r: Result<string, string>) {
    match r { Err(e) => { if len(e) == 0 { exit(73) } }, Ok(_) => exit(74) }
}
fn main() {
    if !regex.is_match("\\p{Han}+", "A游隼🐔") { exit(1) }
    if regex.fullmatch("[0-9]+", "123b") || !regex.fullmatch("[0-9]+", "123") { exit(2) }
    if number(regex.find("🐔", "鸡🐔")) != 3 { exit(3) }
    if number(regex.find("a", "b")) != -1 { exit(4) }
    if number(regex.find("^", "a")) != 0 { exit(5) }
    if number(regex.count("(?=.)", "鸡🐔a")) != 3 { exit(6) }
    if number(regex.count("[0-9]+", "42 9 17")) != 3 { exit(7) }
    if text_value(regex.capture("([A-Z]+)([0-9]+)", "ABC42", 2)) != "42" { exit(8) }
    if text_value(regex.replace("a", "aaa", "x")) != "xaa" { exit(9) }
    if text_value(regex.replace_all("([0-9])", "鸡0🐔2", "[$1]")) != "鸡[0]🐔[2]" { exit(10) }
    if text_value(regex.capture("(a.b)", "a\0b", 0)) != "a\0b" { exit(11) }
    if text_value(regex.replace_all("", "游隼", "|")) != "|游|隼|" { exit(12) }
    bad(regex.capture("(a)?b", "b", 1))
    bad(regex.capture(".", "", 0))
    bad(regex.capture("x", "x", 65536))
    bad(regex.replace_all("(","a","a"))
    match regex.check("[") { Err(e) => println("syntax"), Ok(_) => exit(13) }
    if number(regex.check("[a-z]")) != 1 { exit(14) }
    let raw = array(byte, 1)
    raw[0] = byte(255)
    match regex.find(".", freeze(raw, 1)) { Err(_) => println("utf8"), Ok(_) => exit(15) }
    let big = array(byte, 32768)
    let i = 0
    while i < len(big) {
        big[i] = byte(97)
        i = i + 1
    }
    if len(text_value(regex.replace_all("a", freeze(big, 32768), "aa"))) != 65536 { exit(16) }
    bad(regex.replace_all("a", freeze(big, 32768), "aaa"))
    println("done")
}
KUN
printf 'syntax\nutf8\ndone\n' >"$tmp/expected"
timeout 40 bin/kun run --checked "$tmp/test.kun" >"$tmp/vm"
bin/kun build "$tmp/test.kun" "$tmp/test"
timeout 30 "$tmp/test" >"$tmp/elf"
cmp "$tmp/expected" "$tmp/vm"
cmp "$tmp/elf" "$tmp/vm"
test "$(bin/kun run examples/regex.kun)" = "$(printf '游隼\n游隼 若干 只')"
printf '%s\n' 'PASS: std.regex Unicode PCRE2, positions, captures, substitutions, zero-width matches, limits and invalid UTF-8.'
