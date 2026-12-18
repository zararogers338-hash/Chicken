#!/bin/sh
# Generic containers dispatch through the typed HCL helpers emitted by Kun.
set -eu
cd "$(dirname "$0")/.."
export LC_ALL=C
tmp=$(mktemp -d "${TMPDIR:-/tmp}/kun-containers.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
trap 'exit 130' INT
trap 'exit 143' HUP TERM
fail() { printf 'FAIL: containers: %s\n' "$*" >&2; exit 1; }

cat >"$tmp/good.kun" <<'KUN'
fn require(ok: bool) {
    if !ok { exit(91) }
}
fn main() {
    let mode = read()
    let xs: List<int> = List<int>()
    if mode == 65u { println(xs.pop()) }
    if mode == 66u { println(xs.get(-1)) }
    if mode == 67u { xs.push(1); xs.set(1, 3) }
    if mode == 68u { xs.push(1); println(xs.get(1)) }
    let i = 0
    while i < 130 {
        xs.push(i)
        i = i + 1
    }
    xs.set(0, -4)
    require(xs.len() == 130 && xs.get(0) == -4 && xs.get(64) == 64)
    require(xs.pop() == 129 && xs.len() == 129)
    match xs.try_get(0) {
        Some(first) => { require(first == -4) }
        None => { exit(92) }
    }
    match xs.try_get(129) {
        Some(past) => { exit(93) }
        None => { println("list") }
    }
    match xs.try_get(-1) {
        Some(neg) => { exit(94) }
        None => { require(xs.len() == 129) }
    }

    // At capacity 8, a, i and q start in the same bucket.
    let words = Map<string, string>()
    words.put("a", "one")
    words.put("i", "two")
    words.put("q", "three")
    require(words.remove("a") && !words.remove("a"))
    words.put("q", "updated")
    require(words.len() == 2 && words.get("q", "absent") == "updated")
    require(words.get("a", "fallback") == "fallback")
    words.put("鸡", "窝")
    words.put("", "")
    words.put("a\0z", "NUL")
    words.put("a", "again")
    words.put("b", "growth")
    words.put("c", "still here")
    kfc()
    require(words.len() == 8 && words.has("i") && words.has("鸡"))
    require(words.get("a\0z", "") == "NUL" && words.get("a", "") == "again")
    match words.try_get("") {
        Some(empty) => { require(empty == "") }
        None => { exit(95) }
    }
    match words.try_get("missing") {
        Some(missing) => { exit(96) }
        None => { println("map") }
    }

    // Values and deleted references must follow the KFC policy of T.
    let birds = List<ch>()
    let nest = Map<string, ch>()
    gcstep(1)
    i = 0
    while i < 10 {
        birds.push(hen())
        i = i + 1
    }
    nest.put("bird", cock())
    kfc()
    require(live() == 11 && alive(birds.get(0)) && alive(nest.get("bird", none)))
    while birds.len() > 0 { birds.pop() }
    require(nest.remove("bird"))
    kfc()
    require(live() == 0)
    gcstep(512)
    println("kfc")

    // Exercise all fourteen concrete layouts in the same compilation unit.
    let ls = List<string>()
    ls.push("x")
    require(ls.pop() == "x")
    let mi = Map<string, int>()
    mi.put("z", 0)
    require(mi.get("z", 99) == 0)
    let bf = List<bool>()
    bf.push(false)
    let bm = Map<string, bool>()
    bm.put("", bf.pop())
    require(bm.has("") && !bm.get("", true))
    let bytes_list = List<byte>()
    bytes_list.push(byte(255))
    let bytes_map = Map<string, byte>()
    bytes_map.put("x", bytes_list.pop())
    require(bytes_map.get("x", byte(0)) == byte(255))
    let ul = List<uint>()
    ul.push(18446744073709551615u)
    let um = Map<string, uint>()
    um.put("x", ul.pop())
    require(um.get("x", 0u) == 18446744073709551615u)
    let fl = List<float>()
    fl.push(1.5)
    let fm: Map<string, float> = Map<string, float>()
    fm.put("x", fl.pop())
    require(fm.get("x", 0.0) == 1.5)
    println("types")
}
KUN

printf '%s\n' list map kfc types >"$tmp/expected"
bin/kun run --checked "$tmp/good.kun" </dev/null >"$tmp/vm"
cmp "$tmp/expected" "$tmp/vm"
if [ "${KUN_TEST_REGISTERS:-0}" = 1 ]; then
    bin/kun build -O --checked "$tmp/good.kun" "$tmp/app"
else
    bin/kun build --checked "$tmp/good.kun" "$tmp/app"
fi
"$tmp/app" </dev/null >"$tmp/native"
cmp "$tmp/expected" "$tmp/native"
for mode in A B C D; do
    rc=0
    printf '%s' "$mode" | "$tmp/app" >"$tmp/out" 2>"$tmp/err" || rc=$?
    [ "$rc" -eq 70 ] && grep -q 'List index out of range' "$tmp/err" ||
        fail "expected a list bounds error for $mode, got $rc"
done

reject() {
    printf 'fn main() { %s }\n' "$1" >"$tmp/reject.kun"
    rc=0
    bin/kun check "$tmp/reject.kun" >"$tmp/out" 2>"$tmp/err" || rc=$?
    [ "$rc" -eq 65 ] && [ -s "$tmp/err" ] || fail "accepted $1"
}
reject 'let x = List<int>(); x.push(1.5)'
reject 'let x = List<bool>(); x.set(0, 1)'
reject 'let x = Map<string, float>(); x.put(1, 0.5)'
reject 'let x = Map<string, ch>(); x.put("x", "not a handle")'
reject 'let x = Map<string, int>(); println(x.get("x", false))'
reject 'let x = Map<int, float>()'
printf '%s\n' 'PASS: generic collections, growth, collisions, typed lookups, bounds, KFC and all scalar element types.'
