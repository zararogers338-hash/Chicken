#!/bin/sh
# Compile one fixture for positive cases and input-driven rejection cases.
set -eu
cd "$(dirname "$0")/.."
export LC_ALL=C
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' 0
trap 'exit 1' HUP INT TERM
cat >"$tmp/strings.kun" <<'KUN'
import std.string

fn expect(ok: bool) {
    if !ok { exit(1) }
}

fn main() {
    let mode = read()
    let buf = array(byte, 4)
    buf[0] = byte(237)
    buf[1] = byte(160)
    buf[2] = byte(128)
    let surrogate = freeze(buf, 3)
    if mode == 97u { println(string.int("9223372036854775808")) }
    if mode == 98u { println(string.int("-9223372036854775809")) }
    if mode == 99u { println(string.int("12x")) }
    if mode == 100u { println(string.float("-.")) }
    if mode == 101u { println(string.float("2e+")) }
    if mode == 102u { println(string.float("2e289")) }
    if mode == 103u { println(string.float("1.2.3")) }
    if mode == 104u { println(string.slice("鸡", 0, 2)) }
    if mode == 105u { println(string.len(surrogate)) }
    if mode == 106u { println(len(string.split("text", ""))) }
    if mode == 107u { println(string.float("1234567890123456789")) }

    expect(!string.valid(surrogate))
    buf[0] = byte(192)
    expect(!string.valid(freeze(buf, 2)))
    buf[0] = byte(244)
    buf[1] = byte(144)
    buf[3] = byte(128)
    expect(!string.valid(freeze(buf, 4)))
    buf[1] = byte(143)
    expect(string.valid(freeze(buf, 4)))
    expect(!string.valid(freeze(buf, 3)))

    let text = "A鸡🐤é\0B"
    expect(len(text) == 13 && string.len(text) == 7)
    expect(string.slice(text, 1, 3) == "鸡🐤")
    expect(string.slice(text, 7, 7) == "")
    expect(string.slice("", 0, 0) == "")
    expect(string.find(text, "é") == 3)
    expect(string.find(text, "\0B") == 5)
    expect(string.find(text, "é") == -1)
    expect(string.find("", "") == 0)
    expect(string.contains("abababac", "ababac"))
    expect(!string.contains("aaa", "aaaa"))
    expect(string.trim(" \t\r鸡\n ") == "鸡")
    expect(string.trim("\t\t") == "")
    expect(string.concat("鸡", "🐤") == "鸡🐤")

    gcstep(1)
    let parts = string.split("::鸡::::🐤::", "::")
    kfc()
    expect(len(parts) == 5 && parts[0] == "" && parts[2] == "" && parts[4] == "")
    expect(string.join(parts, "/") == "/鸡//🐤/")
    expect(string.join(array(string, 0), "-") == "")
    expect(len(string.split("", ",")) == 1)
    expect(string.replace("aaaaa", "aa", "🐤") == "🐤🐤a")
    expect(string.replace("aba", "a", "") == "b")
    expect(string.int("+00042") == 42)
    expect(string.int("-9223372036854775808") == -9223372036854775808)
    expect(string.int("9223372036854775807") == 9223372036854775807i)
    expect(string.from_int(-9223372036854775808) == "-9223372036854775808")
    expect(string.from_int(0) == "0")
    expect(string.from_int(9223372036854775807i) == "9223372036854775807")
    expect(string.float("-12.50e-1") == -1.25)
    expect(string.float("+.5E+2") == 50.0)
    expect(string.float("12.") == 12.0)
    println("std.string OK")
}
KUN
printf 'std.string OK\n' >"$tmp/expected"
bin/kun run "$tmp/strings.kun" </dev/null >"$tmp/output"
cmp "$tmp/expected" "$tmp/output"
bin/kun build --checked "$tmp/strings.kun" "$tmp/test"
"$tmp/test" </dev/null >"$tmp/output"
cmp "$tmp/expected" "$tmp/output"
for mode in a b c d e f g h i j k; do
    rc=0
    printf '%s' "$mode" | "$tmp/test" >"$tmp/output" 2>"$tmp/err" || rc=$?
    if [ "$rc" != 65 ] || [ -s "$tmp/output" ] || ! grep -q '^std.string: ' "$tmp/err"; then
        printf 'FAIL: std.string invalid input %s, status %s\n' "$mode" "$rc" >&2
        cat "$tmp/err" >&2
        exit 1
    fi
done
printf '%s\n' 'PASS: std.string UTF-8 indexing, split/join, replacement, numeric limits and malformed inputs.'
