#!/bin/sh
# Build once for both success and bounds checks; a compiler rejection is not a pass.
set -eu
cd "$(dirname "$0")/.."
export LC_ALL=C
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' 0
trap 'exit 1' HUP INT TERM

cat >"$tmp/collections.kun" <<'KUN'
import std.collections
import std.string

fn require(ok: bool, code: int) {
    if !ok { println(code); exit(1) }
}

fn queue_test() {
    let q = collections.queue()
    let i = 0
    while i < 8 { collections.push(q, i); i = i + 1 }
    i = 0
    while i < 5 { require(collections.shift(q) == i, 11); i = i + 1 }
    i = 8
    while i < 13 { collections.push(q, i); i = i + 1 }
    // The eighth slot wraps before the grow. Preserve logical FIFO order.
    let snap = collections.array(q)
    require(len(snap) == 8 && snap[0] == 5 && snap[7] == 12, 12)
    collections.push(q, 13)
    collections.unshift(q, 4)
    require(collections.pop(q) == 13, 13)
    i = 4
    while i <= 12 { require(collections.shift(q) == i, 14); i = i + 1 }
    require(q.size == 0, 15)
}

fn sort_test() {
    let q = collections.list()
    collections.sort(q)
    collections.unshift(q, -4)
    collections.push(q, 2)
    collections.push(q, 0)
    collections.push(q, -4)
    collections.push(q, -9)
    collections.push(q, 2)
    let alias = q
    let snap = collections.array(q)
    collections.update(alias, 1, 7)
    require(snap[1] == 2 && collections.at(q, 1) == 7, 21)
    snap[0] = 99
    require(collections.at(alias, 0) == -4, 22)
    collections.sort(q)
    let sorted = collections.array(alias)
    require(len(sorted) == 6 && sorted[0] == -9 && sorted[1] == -4, 23)
    require(sorted[2] == -4 && sorted[3] == 0 && sorted[4] == 2 && sorted[5] == 7, 24)
}

fn collision_test() {
    let t = collections.map()
    // All three start in bin 7 of the initial eight slots, so probes wrap.
    collections.put(t, "e", 11)
    collections.put(t, "m", 22)
    collections.put(t, "u", 33)
    require(collections.remove(t, "e") && !collections.remove(t, "e"), 31)
    require(collections.get(t, "u", -1) == 33, 32)
    collections.put(t, "m", 42)
    require(t.size == 2 && collections.get(t, "m", -1) == 42, 33)
    collections.put(t, "e", 0)
    require(t.used == 3 && t.size == 3 && collections.has(t, "e"), 34)
    require(collections.get(t, "e", -1) == 0 && collections.get(t, "none", -1) == -1, 35)
    // Seven used slots, only one live. The next unused bin triggers compaction.
    let sparse = collections.map()
    collections.put(sparse, "a", 42)
    let i = 1
    while i < 7 {
        let key = string.slice("abcdefg", i, i + 1)
        collections.put(sparse, key, i)
        require(collections.remove(sparse, key), 36)
        i = i + 1
    }
    require(sparse.used == 7 && sparse.size == 1, 37)
    collections.put(sparse, "h", 8)
    require(len(sparse.tags) == 8 && sparse.used == 2 && sparse.size == 2, 38)
    require(collections.get(sparse, "a", 0) == 42, 39)
}

fn growth_test() {
    let t = collections.map()
    collections.put(t, "鸡\0甲", 41)
    collections.put(t, "鸡\0乙", 42)
    let before = autos()
    gcstep(12)
    let i = 0
    while i < 65 {
        collections.put(t, string.from_int(i), 0 - i)
        i = i + 1
    }
    kfc()
    require(autos() > before && t.size == 67 && len(t.tags) >= 128, 41)
    require(collections.get(t, string.concat("鸡", "\0乙"), 0) == 42, 42)
    require(collections.get(t, "鸡\0甲", 0) == 41 && !collections.has(t, "鸡"), 43)
    i = 0
    while i < 65 {
        require(collections.get(t, string.from_int(i), 1) == 0 - i, 44)
        i = i + 1
    }
    let keys = collections.keys(t)
    let old = keys[0]
    keys[0] = "different"
    require(collections.has(t, old) && !collections.has(t, "different"), 45)
    let snapshot = collections.keys(t)
    require(len(snapshot) == 67, 46)
    i = 0
    while i < len(snapshot) {
        require(collections.remove(t, snapshot[i]), 47)
        i = i + 1
    }
    kfc()
    require(t.size == 0 && snapshot[0] == old && len(snapshot[66]) > 0, 48)
}

fn set_test() {
    let s = collections.set()
    require(collections.add(s, "🐤\0") && !collections.add(s, string.concat("🐤", "\0")), 51)
    require(collections.count(s) == 1 && !collections.contains(s, "🐤"), 52)
    require(collections.add(s, "🐤") && collections.add(s, ""), 53)
    kfc()
    require(collections.discard(s, "🐤\0") && !collections.discard(s, "🐤\0"), 54)
    require(!collections.contains(s, "🐤\0") && collections.contains(s, "🐤"), 55)
    require(collections.contains(s, "") && collections.count(s) == 2, 56)
}

fn main() {
    let mode = read()
    if mode == 65u { println(collections.pop(collections.list())) }
    if mode == 66u { collections.update(collections.list(), -1, 0) }
    queue_test()
    sort_test()
    collision_test()
    growth_test()
    set_test()
    println("std.collections OK")
}
KUN

printf 'std.collections OK\n' >"$tmp/expected"
bin/kun run "$tmp/collections.kun" </dev/null >"$tmp/vm" || { cat "$tmp/vm" >&2; exit 1; }
cmp "$tmp/expected" "$tmp/vm"
bin/kun build --checked "$tmp/collections.kun" "$tmp/test"
"$tmp/test" </dev/null >"$tmp/native" || { cat "$tmp/native" >&2; exit 1; }
cmp "$tmp/expected" "$tmp/native"
for mode in A B; do
    rc=0
    printf '%s' "$mode" | "$tmp/test" >"$tmp/out" 2>"$tmp/err" || rc=$?
    [ "$rc" = 65 ] && [ ! -s "$tmp/out" ] &&
        grep -Fxq 'std.collections: list index out of range' "$tmp/err" ||
        { printf 'FAIL: bad list operation %s, exit %s\n' "$mode" "$rc" >&2; exit 1; }
done
printf '%s\n' 'PASS: std.collections FIFO, wrapped sort, snapshots, probing, rehash, KFC roots, sets and bounds.'
