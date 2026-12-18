#!/bin/sh
# All user programs run on the bundled Chicken VM, in disposable sessions.
set -eu
cd "$(dirname "$0")/.."
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
trap 'exit 1' HUP INT TERM
printf 's\nbt\np a\np b\nfinish\nlocals\nc\n' |
    bin/kun debug examples/add.kun >"$d/out" 2>"$d/log"
test "$(cat "$d/out")" = 42
grep -Fq '#1 ' "$d/log"
grep -Fq 'a = 20  (int)' "$d/log"
grep -Fq 'b = 22  (int)' "$d/log"
grep -Fq 'answer = 42  (int)' "$d/log"

printf 'bt\np n\nframe 1\np n\nc\n' |
    bin/kun debug --break 3 --continue examples/factorial.kun >"$d/out" 2>"$d/log"
test "$(cat "$d/out")" = 40320
grep -Fq '#8 ' "$d/log"
grep -Fq 'n = 1  (int)' "$d/log"
grep -Fq 'n = 2  (int)' "$d/log"

printf 'p n\nbt\nc\n' |
    bin/kun debug examples/modules/main.kun -b examples/modules/arithmetic.kun:4 -c >"$d/out" 2>"$d/log"
test "$(cat "$d/out")" = '坤语言42'
grep -Fq 'n = 21  (int)' "$d/log"
grep -Fq 'main.kun:6' "$d/log"

printf 'p i\nc\np i\nc\np i\nd all\nc\n' |
    bin/kun debug examples/generics.kun -b 25 -c >"$d/out" 2>"$d/log"
bin/generics >"$d/expected"
cmp "$d/out" "$d/expected"
for i in 0 1 2; do grep -Fq "i = $i  (int)" "$d/log"; done
test "$(grep -c '^\[breakpoint\]' "$d/log")" = 3

printf 'p reason\nn\np reason\np i\nc\np answer\nd all\nc\n' |
    bin/kun debug examples/generics.kun -b 27 -b 26 -c >"$d/out" 2>"$d/log"
grep -Fq 'reason = "除数不能为零"' "$d/log"
grep -Fq 'Unknown variable: reason' "$d/log"
grep -Fq 'answer = 42  (int)' "$d/log"
cmp "$d/out" "$d/expected"

cat >"$d/data input.kun" <<'KUN'
fn main() {
    let word = "游隼"
    let value = -123
    let ratio = 1.5
    let ok = value < 0
    let a = array(int, 2)
    a[0] = 42
    let input = read()
    println(input)
}
KUN
printf A >"$d/stdin"
printf 'locals\nc\n' |
    bin/kun debug --checked --stdin "$d/stdin" -b 9 -c "$d/data input.kun" >"$d/out" 2>"$d/log"
test "$(cat "$d/out")" = 65
grep -Fq 'word = "游隼"' "$d/log"
grep -Fq 'value = -123' "$d/log"
grep -Fq 'ratio = 1.5' "$d/log"
grep -Fq 'ok = true' "$d/log"
grep -Fq 'a = [42, 0]' "$d/log"
if bin/kun debug examples/add.kun -b 4 -c >"$d/out" 2>"$d/log"; then exit 1; fi
grep -Fq 'no executable statement' "$d/log"
printf 'fn main() { exit(23) }\n' >"$d/status.kun"
rc=0
bin/kun debug "$d/status.kun" -c >"$d/out" 2>"$d/log" || rc=$?
test "$rc" = 23
printf '%s\n' 'PASS: Kun VM debugger, line breakpoints, recursion, stepping, locals, modules, UTF-8, stdin and exit status.'
timeout 40s python3 -I -B tests/debug17_dap.py

