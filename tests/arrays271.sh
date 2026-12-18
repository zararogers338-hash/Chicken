#!/bin/sh
# VM and native parity including fallback after a partially full list.
set -eu
cd "$(dirname "$0")/.."
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
trap 'exit 1' HUP INT TERM
export KUN_NATIVE_BACKEND=register KUN_CACHE_DIR="$d/cache"
unset KUN_ARRAY_BACKEND
cat >"$d/loops.kun" <<'KUN'
fn memory() {
    print(blocks()); print(" ")
    print(cells()); print(" ")
    print(arena()); print(" ")
    print(peak()); print(" ")
    print(swept()); print(" ")
    print(cycles()); print(" ")
    println(autos())
}

fn test(n: int, offset: int) {
    let buffer = array(int, n)
    let alias = buffer
    let i = offset
    while i < n {
        buffer[i] = 5 * i - offset
        i = i + 1
    }
    let total = 42
    i = 0
    while i < len(alias) {
        total = total - alias[i]
        i = i + 1
    }
    println(total)
    let xs = List<int>()
    let ys = xs
    xs.push(-42)
    i = offset
    while i < n {
        xs.push(5 * i - offset)
        i = i + 1
    }
    kfc()
    memory()
    let sum = 0
    let end = ys.len()
    i = 0
    while i < end {
        sum = sum + ys.get(i)
        i = i + 1
    }
    if total + sum != 0 || i != end { exit(42) }
    if end > 1 && alias[n - 1] != ys.get(end - 1) { exit(43) }
    memory()
}

fn main() {
    gcstep(1)
    test(0, 0)
    test(1, 1)
    test(1, 0)
    test(7, 1)
    test(8, 1)
    test(9, 1)
    test(19, 5)
    test(3001, 21)
    let other = array(int, 8)
    let i = 0
    while i < 4 {
        other[i] = i + 4
        i = i + 1
    }
    i = 4
    while i < 8 {
        other[i] = i
        i = i + 1
    }
    println(other[3] + other[7])
    let total = 0
    i = 0
    let end = 0
    while i < 7 {
        i = i + 1
        end = end + other[i]
    }
    i = 0
    while i < 7 {
        total = total + other[i]
        i = i + 1
    }
    println(total + end)
    println("OK")
}
KUN
bin/kun build --opt-stats "$d/loops.kun" "$d/fast" 2>"$d/stats" ||
    { cat "$d/stats" >&2; exit 1; }
grep -Eq 'array_loops=([4-9]|[1-9][0-9]+)( |$)' "$d/stats"
KUN_ARRAY_BACKEND=reference bin/kun build --opt-stats "$d/loops.kun" "$d/slow" 2>"$d/slow.stats"
grep -Eq 'array_loops=0( |$)' "$d/slow.stats"
bin/kun bytecode -O "$d/loops.kun" "$d/loops.cvm"
timeout 15 seed/egg-system "$d/loops.cvm" >"$d/vm"
timeout 15 "$d/fast" >"$d/actual"
timeout 15 "$d/slow" >"$d/reference"
cmp "$d/vm" "$d/actual"
cmp "$d/reference" "$d/actual"
grep -Fxq OK "$d/actual"
echo 'PASS: contiguous array/list loops, nonzero starts, aliases, growth, empty ranges and KFC metrics.'

cat >"$d/fault.kun" <<'KUN'
fn main() {
    let mode = read()
    let a = array(int, 5)
    let xs = List<int>()
    xs.push(0)
    let total = 0
    let i = 0
    let large = int(9223372036854775807u)
    if mode == 65u {
        while i < 6 {
            a[i] = i
            i = i + 1
        }
    }
    if mode == 66u {
        i = -1
        while i < 1 {
            total = total + a[i]
            i = i + 1
        }
    }
    if mode == 67u {
        while i < 2 {
            total = total + xs.get(i)
            i = i + 1
        }
    }
    if mode == 68u {
        while i < 3 {
            a[i] = i + large
            i = i + 1
        }
    }
    if mode == 69u {
        a[1] = large
        total = 1
        while i < 2 {
            total = total + a[i]
            i = i + 1
        }
    }
    if mode == 70u {
        while i < 2 {
            xs.push(i + large)
            i = i + 1
        }
    }
    println(total)
    exit(44)
}
KUN
bin/kun build --opt-stats "$d/fault.kun" "$d/fault" 2>"$d/fault.stats" ||
    { cat "$d/fault.stats" >&2; exit 1; }
grep -Eq 'array_loops=[1-9]' "$d/fault.stats"
bin/kun bytecode -O "$d/fault.kun" "$d/fault.cvm"
for mode in A B C D E F; do
    vm=0; fast=0
    printf %s "$mode" | timeout 10 seed/egg-system "$d/fault.cvm" >"$d/v" 2>"$d/ve" || vm=$?
    printf %s "$mode" | timeout 10 "$d/fault" >"$d/f" 2>"$d/fe" || fast=$?
    test "$vm" -eq "$fast" && test "$vm" -ne 0 && test "$vm" -ne 44 && test "$vm" -ne 124 || exit 1
    cmp "$d/v" "$d/f"
    cmp "$d/ve" "$d/fe"
done
echo 'PASS: array and list bounds, negative index, store, push and reduction overflow preserve VM diagnostics.'
