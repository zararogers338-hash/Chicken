#!/bin/sh
# Contrast the new heap calls with the original KFC bytecode. Keep the
# two collection-loop optimizers out of the allocator decision.
set -eu
cd "$(dirname "$0")/.."
d=$(mktemp -d)
trap 'rm -rf -- "$d"' EXIT
trap 'exit 1' HUP INT TERM
export KUN_NATIVE_BACKEND=register KUN_CACHE_DIR="$d/cache"
export KUN_ARRAY_BACKEND=reference KUN_COUNT_BACKEND=reference
unset KUN_GC_BACKEND
cat >"$d/arena.kun" <<'KUN'
struct Holder {
    numbers: ints
    names: strs
    tag: int
}

fn memory() {
    print(blocks()); print(" ")
    print(cells()); print(" ")
    print(arena()); print(" ")
    print(peak()); print(" ")
    print(swept()); print(" ")
    print(cycles()); print(" ")
    println(autos())
}

fn main() {
    // Grow the frontier, trim its tail, then ensure reclaimed cells are clear.
    let large = array(int, 450000)
    large[0] = 73
    large[449999] = 1
    large = resize(large, 53)
    kfc()
    memory()
    let xs = List<string>()
    let data = array(string, 111)
    let a = array(int, 3333)
    let b = array(int, 100)
    let c = array(int, 4004)
    data[0] = "首项"
    a[44] = 17
    let retained = new Holder(a, data, 29)
    let i = 0
    while i < 700 {
        if i % 40 == 0 { gcstep(1) }
        if i % 40 == 5 { gcstep(89) }
        if i % 2 == 0 {
            b = resize(b, i + i % 49 * 13)
        } else {
            b = array(int, i % 35 * 34)
        }
        let before = len(data)
        data = resize(data, 1024 + i % 97)
        if data[0] != "首项" { exit(86) }
        if len(data) > before && data[before] != "" { exit(88) }
        data[len(data) - 1] = "last"
        let p = 0
        while p < len(b) {
            if b[p] != 0 { exit(87) }
            p = p + 1
        }
        c = resize(c, 10 + i % 267 * 20)
        xs.push("abc")
        if xs.get(i) != "abc" { exit(81) }
        if i % 17 == 0 { kfc(); memory() }
        i = i + 1
    }
    kfc()
    if retained.numbers[44] != 17 || retained.names[0] != "首项" || retained.tag != 29 { exit(91) }
    if large[0] != 73 || xs.get(0) != "abc" || xs.len() != 700 { exit(92) }
    memory()
    println("OK")
}
KUN
compare_heap() {
    src=$1
    bin/kun build --force --opt-stats "$src" "$d/fast" 2>"$d/fast.stats" ||
        { cat "$d/fast.stats" >&2; exit 1; }
    KUN_GC_BACKEND=reference bin/kun build --force --opt-stats "$src" "$d/ref" 2>"$d/ref.stats" ||
        { cat "$d/ref.stats" >&2; exit 1; }
    grep -Eq 'gc_sites=[1-9]' "$d/fast.stats"
    grep -Eq 'gc_sites=0( |$)' "$d/ref.stats"
    timeout 20 "$d/fast" >"$d/actual"
    timeout 20 "$d/ref" >"$d/expected"
    cmp "$d/actual" "$d/expected"
    grep -Fxq OK "$d/actual"
}
compare_heap "$d/arena.kun"
bin/kun bytecode -O "$d/arena.kun" "$d/arena.cvm"
timeout 20 seed/egg-system "$d/arena.cvm" >"$d/vm"
cmp "$d/vm" "$d/actual"
test "$(wc -l <"$d/vm")" -eq 45
echo 'PASS: KFC native and reference allocation, resizing, tail reuse, masks, automatic and manual collection agree on all seven counters.'
compare_heap tests/maps25.kun
compare_heap tests/json26.kun
echo 'PASS: KFC fallback agrees on maps, JSON documents and retained references.'
