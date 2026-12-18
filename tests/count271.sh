#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
trap 'exit 1' HUP INT TERM
export KUN_NATIVE_BACKEND=register KUN_CACHE_DIR="$d/cache"
unset KUN_GC_BACKEND KUN_COUNT_BACKEND
cat >"$d/work.kun" <<'KUN'
fn series(m: Map<string,int>, k: string, n: int, delta: int) {
    let i = 0
    while i < n {
        m.put(k, m.get(k, 14) - delta)
        i = i + 1
    }
    println(i)
    println(m.get(k, 7))
}
fn scan(a: ints, offset: int, x: int, high: int) {
    let i = offset
    let total = 33
    let n = 0
    while i < len(a) {
        let v = a[i]
        if v >= x && v < high {
            total = total - v
            n = n + 1
        }
        i = i + 1
    }
    println(total)
    println(n)
    i = offset
    while i < len(a) {
        let item = a[i]
        if item >= 5 && item < 92 { total = total + item }
        i = i + 1
    }
    println(total)
}
fn main() {
    let m = Map<string,int>()
    let k = "x\0鸡"
    series(m,k,0,0)
    series(m,k,5,-8)
    series(m,k,243,13)
    let i = 0
    while i < 110 {
        m.put(k, m.get(k, 9) + i)
        i = i + 1
    }
    println(m.get(k,0))
    let a = array(int,1001)
    i = 0
    while i < len(a) {
        a[i] = (i * 179) % 355 - 172
        i = i + 1
    }
    scan(a, 0, -65, 70)
    scan(a, 987, 10, 10)
    scan(a, 1001, -1, 3)
    scan(a, 1002, 97, 300)
    scan(array(int,0), 0, 0, 8)
    println("OK")
}
KUN
cat >"$d/overflow.kun" <<'KUN'
fn main() {
    let m = Map<string,int>()
    let k = "a"
    let i = 0
    m.put(k,int(9223372036854775805u))
    while i < 99 {
        m.put(k,m.get(k,0) + 1)
        i = i + 1
    }
    println("bad")
}
KUN
cat >"$d/filtererr.kun" <<'KUN'
fn main() {
    let a = array(int,5)
    a[2] = 23
    let total = int(9223372036854775805u)
    let i = 0
    while i < len(a) {
        let x = a[i]
        if x >= 1 && x < 24 {
            total = total + x
        }
        i = i + 1
    }
    println(total)
}
KUN
for name in work overflow filtererr; do
    src="$d/$name.kun"
    bin/kun build --force --opt-stats "$src" "$d/fast" 2>"$d/stats" ||
        { cat "$d/stats" >&2; exit 1; }
    if [ "$name" != filtererr ]; then grep -Eq 'key_loops=[1-9]' "$d/stats"; fi
    if [ "$name" != overflow ]; then grep -Eq 'filter_loops=[1-9]' "$d/stats"; fi
    KUN_COUNT_BACKEND=reference bin/kun build --force -O "$src" "$d/ref"
    bin/kun bytecode --force -O "$src" "$d/code.cvm"
    vm=0
    timeout 10 seed/egg-system "$d/code.cvm" >"$d/exp" 2>"$d/editor" || vm=$?
    if [ "$name" = work ]; then
        test "$vm" = 0 && grep -Fxq OK "$d/exp"
    else
        test "$vm" = 70 && grep -q E0313 "$d/editor"
    fi
    for variant in fast ref; do
        rc=0
        timeout 10 "$d/$variant" >"$d/out" 2>"$d/err" || rc=$?
        test "$rc" = "$vm"
        cmp "$d/exp" "$d/out"
        cmp "$d/editor" "$d/err"
    done
done
echo 'PASS: stable-key updates and filtered reductions, aliasing, offsets, empty input and overflow diagnostics.'
