#!/bin/sh
# Kun 0.20 closure and iteration checks. All source fixtures are temporary.
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
limit() { timeout -k 2s 45s "$@"; }

cat >"$tmp/closures.kun" <<'KUN'
import std.string
fn offset(delta: int) -> Fn<int, int> {
    return (x: int) => x + delta
}
fn apply_twice(f: Fn<int, int>, n: int) -> int {
    return f(f(n))
}
fn capture_heap(n: int) -> Fn<int, int> {
    let values = array(int, 2)
    values[1] = n
    let bird = hen()
    teach(bird, 0, 5)
    let points = [2, 4]
    return x => x + values[1] + trait(bird, 0) + points.get(1)
}
fn suffix(s: string) -> Fn<string, string> {
    let joined = string.concat("鸡", s)
    return x => string.concat(x, joined)
}
fn churn() {
    let i = 0
    while i < 800 {
        let temporary = array(int, 128)
        temporary[0] = i
        gcstep(64)
        i = i + 1
    }
    kfc()
}
fn main() {
    let delta = 5
    let f: Fn<int, int> = x => x + delta
    delta = 30
    if f(4) != 9 { exit(1) }
    let one = offset(1)
    let nine = offset(9)
    let from_heap = capture_heap(32)
    let label = suffix("🐔")
    churn()
    if apply_twice(one, 40) != 42 { exit(2) }
    if apply_twice(nine, 24) != 42 { exit(3) }
    if apply_twice(x => x + delta, 0) != 60 { exit(4) }
    if from_heap(1) != 42 { exit(5) }
    println(label("小"))
    println(apply_twice(one, 40))
    let scores = [72, 85, 93, 60, 98]
    let threshold = 90
    let chosen = scores.filter(x => x >= threshold).map(one)
    if scores.len() != 5 || scores.get(2) != 93 { exit(6) }
    if chosen.len() != 2 || chosen.get(0) != 94 || chosen.get(1) != 99 { exit(7) }
    for item in chosen { println(item) }
    let halves = chosen.map(x => float(x) / 2.0)
    if halves.len() != 2 || halves.get(1) != 49.5 { exit(8) }
    let none_left = scores.filter(x => x > 100)
    if none_left.len() != 0 { exit(9) }
    let blank: List<int> = []
    for empty in blank { exit(10) }
    let check = blank.map(one)
    if check.len() != 0 { exit(11) }
}
KUN
printf '小鸡🐔\n42\n94\n99\n' > "$tmp/expect"
limit bin/kun run --checked "$tmp/closures.kun" >"$tmp/vm"
limit bin/kun build "$tmp/closures.kun" "$tmp/compiled"
limit "$tmp/compiled" >"$tmp/native"
limit bin/kun format "$tmp/closures.kun" >"$tmp/closures.chh4"
limit bin/chicken run "$tmp/closures.chh4" >"$tmp/glyph"
for target in vm native glyph; do cmp "$tmp/expect" "$tmp/$target"; done
printf '%s\n' 'PASS: typed closures, returned environments, callback arguments, captured KFC roots, map/filter and VM/native/glyph parity.'

cat >"$tmp/loops.kun" <<'KUN'
fn bound(calls: ints, x: int) -> int {
    calls[0] = calls[0] + 1
    return x
}
fn main() {
    let count = 0
    let calls = array(int, 1)
    let limit = 4
    let i = 100
    for i in bound(calls, 1)..bound(calls, limit) {
        let score: Fn<int, int> = x => x + i
        count = count + score(0)
        limit = 0
    }
    if count != 6 || calls[0] != 2 || i != 100 { exit(1) }
    for i in 4..4 { exit(2) }
    for i in 5..0 { exit(3) }
    let values = [3, 4]
    for i in values {
        for i in [1, 2] { print(i) }
        print(i)
    }
    println()
    if i != 100 { exit(4) }
    let original = [1, 2, 3]
    for item in original { original.push(item + 1) }
    if original.len() != 6 || original.get(5) != 4 { exit(5) }
    let marker = 99
    let subtotal = 0
    for i in 1..4 {
        let marker = i + 10
        subtotal = subtotal + marker
    }
    for i in 1..3 {
        let marker = i + 20
        subtotal = subtotal + marker
    }
    if subtotal != 79 || marker != 99 { exit(7) }
    let bytes_seen = 0
    for octet in "鸡🐔" { bytes_seen = bytes_seen + 1 }
    if bytes_seen != 7 { exit(6) }
    let ns = array(int, 3)
    ns[1] = 6
    for n in ns { count = count + n }
    println(count)
}
KUN
printf '123124\n12\n' >"$tmp/expect"
limit bin/kun run "$tmp/loops.kun" >"$tmp/vm"
limit bin/kun build --checked "$tmp/loops.kun" "$tmp/loops"
limit "$tmp/loops" >"$tmp/native"
cmp "$tmp/expect" "$tmp/vm"
cmp "$tmp/expect" "$tmp/native"
printf '%s\n' 'PASS: exclusive range, one-time bounds, loop-local iterator shadowing, nested lists, arrays and UTF-8 byte iteration.'

reject() {
    printf '%s\n' "$1" >"$tmp/reject.kun"
    rc=0
    limit bin/kun check "$tmp/reject.kun" >"$tmp/stdout" 2>"$tmp/err" || rc=$?
    if [ "$rc" -ne 65 ] || [ -s "$tmp/stdout" ] || ! grep -Eq "$2" "$tmp/err" || grep -q Traceback "$tmp/err"; then
        cat "$tmp/reject.kun" "$tmp/err" >&2
        exit 1
    fi
}
reject 'fn main(){ let f: Fn<int,int> = x=>x+1; println(f()) }' 'E0905'
reject 'fn main(){ let f: Fn<int,int> = x=>x+1; println(f(0.5)) }' 'E0503|E0905'
reject 'fn main(){ let xs=[1, 2]; let r=xs.filter(x=>x+1) }' 'E0905'
reject 'fn main(){ let f: Fn<float,float> = x=>x+1.0; let xs=[1,2]; let r=xs.map(f) }' 'E0905'
reject 'fn main(){ let f:Fn<int,int>=x=>x+1; let g:Fn<int,int>=x=>f(x)*2 }' 'E0905'
reject 'fn main(){ let xs=[] }' 'E0904'
reject 'fn main(){ let xs=[1, "bad"] }' 'E0503|E0904'
reject 'fn main(){ for i in 42 { println(i) } }' 'E0904'
reject 'fn main(){ for i in 0..2 { println(i) }; println(i) }' 'E0101|E0904'
reject 'fn main(){ for i in 0..2 { let local = i }; println(local) }' 'E0101|E0102|E0904'
printf '%s\n' 'PASS: invalid closure arguments, callback signatures, untyped or mixed literals, non-iterables and escaped binders are rejected.'
