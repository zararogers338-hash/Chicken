#!/bin/sh
# Verify expected outcomes as well as agreement between backends.
set -eu
cd "$(dirname "$0")/.."
root=$PWD
kun="$root/bin/kun"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
export KUN_CACHE_DIR="$tmp/cache"
cd "$tmp"
printf '1\n' >rows.jsonl
cat >handles.kun <<'KUN'
import std.db
import std.num
import std.table
import std.ffi
import std.dataset

fn main() {
    let c = db.open(":memory:")
    let s = db.prepare(c, "SELECT 1")
    let m = num.ones(1, 1)
    let t = table.parse_csv("count\n9\n")
    let l = ffi.open("libm.so.6")
    let f = ffi.bind(l, "sqrt", "(f64)->f64")
    let r = dataset.open("rows.jsonl")
    if c < 1 || m < 1 || s < 1 || t < 1 || l < 1 || f < 1 || r < 1 { exit(1) }
    if num.close(c) >= 0 || num.close(r) >= 0 || num.close(t) >= 0 { exit(2) }
    if num.close(l) >= 0 || num.close(f) >= 0 || num.close(s) >= 0 { exit(3) }
    if db.close(m) >= 0 || db.finalize(c) >= 0 || table.close(m) >= 0 { exit(4) }
    if ffi.release(l) >= 0 || ffi.close(m) >= 0 || dataset.close(c) >= 0 { exit(5) }
    if num.size(m) != 1 || table.rows(t) != 1 || db.step(s) != 1 { exit(6) }
    if ffi.arg_float(f, 1, -1.0 * 0.0) != 0 { exit(7) }
    match ffi.call_float(f) {
        Ok(x) => { if float.bits(x) != 0u { exit(8) } }
        Err(e) => { println(e); exit(9) }
    }
    if ffi.release(f) != 0 || ffi.close(l) != 0 || dataset.close(r) != 0 { exit(10) }
    if db.finalize(s) != 0 || db.close(c) != 0 || table.close(t) != 0 { exit(11) }
    if num.close(m) != 0 { exit(12) }
    let newmatrix = num.ones(1, 1)
    if newmatrix == m || num.close(m) >= 0 || num.close(newmatrix) != 0 { exit(13) }
    let nextdb = db.open(":memory:")
    if nextdb == c || db.close(c) >= 0 || db.close(nextdb) != 0 { exit(14) }
    println("OK")
}
KUN

cat >bits.kun <<'KUN'
import std.num

fn main() {
    let values = array(float, 2050)
    values[0] = -1.0 * 0.0
    values[1] = float.from_bits(1u)
    values[2] = float.from_bits(9218868437227405311u)
    values[2047] = float.from_bits(18442240474082181119u)
    values[2048] = float.from_bits(9223372036854775808u)
    values[2049] = float.from_bits(9223372036854775809u)
    if float.bits(values[0]) != 9223372036854775808u || float.bits(1.0) != 4607182418800017408u { exit(21) }
    let m = num.from_floats(values, 2, 1025)
    let received = array(float, 2050)
    if m < 1 || num.copy_to(m, received) != 0 { exit(22) }
    let i = 0
    while i < len(values) {
        if float.bits(values[i]) != float.bits(received[i]) { exit(23) }
        i = i + 1
    }
    if num.set(m, 0, 3, values[0]) != 0 { exit(24) }
    match num.get(m, 0, 3) {
        Ok(x) => { if float.bits(x) != 9223372036854775808u { exit(25) } }
        Err(e) => { println(e); exit(26) }
    }
    if num.close(m) != 0 { exit(27) }
    println("OK")
}
KUN
printf 'OK\n' >expect
for name in handles bits; do
    "$kun" bytecode "$name.kun" "$name.cvm"
    "$root/seed/egg-system" "$name.cvm" >actual
    cmp expect actual
    for flags in '' '-O' '--b29' '--b29 --checked'; do
        "$kun" build $flags --force "$name.kun" app
        ./app >actual
        cmp expect actual
    done
done
"$kun" format bits.kun >bits.chh4
"$root/bin/chicken" run bits.chh4 >actual
cmp expect actual
# An imported module called float used to be legal and must retain priority.
printf 'pub fn bits(x: int) -> int { return x + 1 }\n' >alias.kun
printf 'import local.alias as float\nfn main() { println(float.bits(41)) }\n' >using.kun
test "$("$kun" run using.kun)" = 42
for expr in 'float.bits(1u)' 'float.from_bits(0.0)'; do
    printf 'fn main() { println(%s) }\n' "$expr" >invalid.kun
    if "$kun" check invalid.kun 2>err; then exit 31; fi
    grep -Fq E0503 err
done
# Even discarding the result must check infinity and NaN before returning.
for word in 9218868437227405312 18444492273895866368; do
    printf 'fn main() { let unused = float.from_bits(%su); println(11) }\n' "$word" >fault.kun
    "$kun" bytecode --force fault.kun fault.cvm
    "$kun" build --force --b29 fault.kun fault
    rc=0
    "$root/seed/egg-system" fault.cvm >out 2>err || rc=$?
    test "$rc" = 70 && test ! -s out && grep -Fq E0314 err || exit 32
    rc=0
    ./fault >native.out 2>native.err || rc=$?
    test "$rc" = 70
    cmp out native.out
    cmp err native.err
done
echo 'PASS: cross-service and stale handles rejected, exact finite float payloads and FFI zero policy, checked bit casts and module alias compatibility.'
