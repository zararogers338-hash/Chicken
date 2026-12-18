#!/bin/sh
# Existing array guards remain in force. Check vector interiors, scalar
# tails, growth, aliasing, reductions and all-or-nothing bailout.
set -eu
cd "$(dirname "$0")/.."
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
trap 'exit 1' HUP INT TERM
export KUN_NATIVE_BACKEND=register KUN_CACHE_DIR="$d/cache"
unset KUN_ARRAY_BACKEND KUN_B29_SIMD
cat >"$d/data.kun" <<'KUN'
fn affine(n: int, start: int, k: int, offset: int) {
    let a = array(int, n)
    let shared = a
    let xs = List<int>()
    xs.push(-23)
    let i = start
    while i < len(a) {
        a[i] = (i - offset) * k + 3
        i = i + 1
    }
    i = start
    while i < n {
        xs.push((i - offset) * k + 3)
        i = i + 1
    }
    let total = -23
    i = 0
    while i < n {
        total = total + shared[i]
        i = i + 1
    }
    let end = xs.len()
    let diff = total
    i = 0
    while i < end {
        diff = diff - xs.get(i)
        i = i + 1
    }
    if diff != 0 || end != n - start + 1 { exit(41) }
    i = start
    while i < n {
        if xs.get(i - start + 1) != shared[i] || shared[i] != (i - offset) * k + 3 { exit(42) }
        i = i + 1
    }
    println(total)
}

fn unsigned_sum(n: int) {
    let a = array(uint, n)
    let high = 18446744073709551615u
    let i = 0
    while i < n {
        a[i] = high
        i = i + 1
    }
    let sum = 0u
    i = 0
    while i < n {
        sum = sum + a[i]
        i = i + 1
    }
    println(sum)
}

fn main() {
    gcstep(9)
    let k = 0
    while k < 65 {
        affine(k, k / 7, 5 - k, 13)
        k = k + 1
    }
    affine(133, 5, 0, 0)
    affine(4099, 3, -7, -4)
    unsigned_sum(777)
    let big = int(9223372036854775807u)
    let a = array(int, 18)
    let i = 0
    while i < 18 {
        a[i] = big - i
        i = i + 1
    }
    println(a[15])
    a[4] = big
    a[5] = 0 - big
    i = 0
    while i < 18 {
        if i < 4 || i > 5 { a[i] = 0 }
        i = i + 1
    }
    let total = 0
    i = 0
    while i < 18 {
        total = total + a[i]
        i = i + 1
    }
    if total != 0 { exit(43) }
    kfc()
    println(blocks())
    println(cells())
    println(arena())
    println(peak())
    println(swept())
    println(cycles())
    println(autos())
    println("OK")
}
KUN
bin/kun build --b29 --opt-stats "$d/data.kun" "$d/packed" 2>"$d/stats" ||
    { cat "$d/stats" >&2; exit 1; }
grep -Eq 'b29_simd=([4-9]|[1-9][0-9]+)( |$)' "$d/stats"
KUN_B29_SIMD=off bin/kun build -O3 --opt-stats "$d/data.kun" "$d/scalar" 2>"$d/off" ||
    { cat "$d/off" >&2; exit 1; }
grep -Eq 'b29_simd=0( |$)' "$d/off"
bin/kun bytecode -O "$d/data.kun" "$d/data.cvm"
timeout 15 seed/egg-system "$d/data.cvm" >"$d/expected"
grep -Fxq OK "$d/expected"
timeout 15 "$d/packed" >"$d/actual"
timeout 15 "$d/scalar" >"$d/baseline"
cmp "$d/expected" "$d/actual"
cmp "$d/expected" "$d/baseline"
echo 'PASS: B-29 SSE2 arrays and lists, negative slopes, aliases, wrapping, checked reductions, growth, tails and KFC counters.'

cat >"$d/errors.kun" <<'KUN'
fn main() {
    let a = array(int, 33)
    let big = int(9223372036854775807u)
    let i = 0
    let mode = read()
    if mode == 65u {
        while i < 33 {
            a[i] = (i + big) - big
            i = i + 1
        }
    }
    if mode == 66u {
        a[8] = big
        a[9] = 1
        a[10] = -1
        let sum = 0
        while i < len(a) {
            sum = sum + a[i]
            i = i + 1
        }
    }
    if mode == 67u {
        while i < 34 {
            a[i] = 5 * i
            i = i + 1
        }
    }
    if mode == 68u {
        let xs = List<int>()
        while i < 33 {
            xs.push(i * big)
            i = i + 1
        }
    }
    exit(44)
}
KUN
bin/kun build -O3 --opt-stats "$d/errors.kun" "$d/errors" 2>"$d/guard" ||
    { cat "$d/guard" >&2; exit 1; }
grep -Eq 'b29_simd=[1-9]' "$d/guard"
bin/kun bytecode -O "$d/errors.kun" "$d/errors.cvm"
for choice in A B C D; do
    vm=0; app=0
    printf %s "$choice" | timeout 10 seed/egg-system "$d/errors.cvm" >"$d/v" 2>"$d/v.err" || vm=$?
    printf %s "$choice" | timeout 10 "$d/errors" >"$d/a" 2>"$d/a.err" || app=$?
    test "$vm" -eq 70 && test "$app" = "$vm" || exit 1
    cmp "$d/v" "$d/a"
    cmp "$d/v.err" "$d/a.err"
done
echo 'PASS: B-29 SIMD fallbacks preserve ordered overflow and bounds diagnostics.'
