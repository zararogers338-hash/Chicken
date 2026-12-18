#!/bin/sh
# The optimized program must not allocate the private record, even when
# compiled through the real command-line driver rather than the pass alone.
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
export KUN_NO_CACHE=1
cat >"$tmp/scalar.kun" <<'KUN'
struct point { x: int, y: int }
fn main() {
    let total = 0
    let i = 0
    while i < 1000 {
        let p: point = new point(i, i+1)
        total = total + p.x + p.y
        i = i + 1
    }
    println(total)
}
KUN
bin/kun ir "$tmp/scalar.kun" >"$tmp/before"
grep -Eq 'CALL gc_alloc ' "$tmp/before"
bin/kun ir --opt-stats "$tmp/scalar.kun" >"$tmp/after" 2>"$tmp/stats"
grep -q 'Kun SROA: records=1 fields=2 reads=2' "$tmp/stats"
if grep -Eq 'CALL gc_alloc ' "$tmp/after"; then exit 1; fi
test "$(bin/kun run "$tmp/scalar.kun")" = 1000000
test "$(bin/kun run -O "$tmp/scalar.kun")" = 1000000
bin/kun build --checked -O "$tmp/scalar.kun" "$tmp/native"
test "$("$tmp/native")" = 1000000
echo 'PASS: nonescaping local record split into typed scalars, allocation gone in optimized IR, VM and ELF output preserved.'

cat >"$tmp/order.kun" <<'KUN'
struct sample { x: int, y: uint, z: float, ok: bool, tag: byte, unused: int }
fn emit(n: int) -> int { print(n); return n }
fn main() {
    let __ksr1 = 9
    let p = new sample(emit(1), 2u, 0.5, true, byte(65), emit(7))
    if p.ok {
        println(p.x + p.x + int(p.y) + int(p.tag) + __ksr1)
        println(p.z)
    }
}
KUN
bin/kun run "$tmp/order.kun" >"$tmp/expected"
bin/kun run --checked --opt-stats "$tmp/order.kun" >"$tmp/actual" 2>"$tmp/order.stats"
grep -q 'records=1 fields=6 reads=6' "$tmp/order.stats"
cmp "$tmp/expected" "$tmp/actual"
grep -qx '1778' "$tmp/actual"

fallback() {
    printf '%s\n' "$1" >"$tmp/keep.kun"
    bin/kun run "$tmp/keep.kun" >"$tmp/expected"
    bin/kun run --opt-stats "$tmp/keep.kun" >"$tmp/actual" 2>"$tmp/stats"
    grep -q 'Kun SROA: records=0' "$tmp/stats"
    cmp "$tmp/expected" "$tmp/actual"
}
t='struct pair{a:int,b:int}'
fallback "$t fn main(){ let p=new pair(1,2);let q=p;q.a=4;println(p.a) }"
fallback "$t fn main(){ let p=new pair(1,2);p.b=6;println(p.b) }"
fallback "$t fn main(){ let p=new pair(1,2);p=new pair(3,4);println(p.a) }"
fallback "$t fn get(v:pair)->int{return v.a} fn main(){let p=new pair(1,2);println(get(p)+p.b)}"
fallback "$t fn make()->pair{let p=new pair(1,2);println(p.b);return p} fn main(){let x=make();println(x.a)}"
fallback "$t fn main(){ let p=new pair(1,2);println(p.b);println(blocks());println(autos()) }"
fallback "$t fn main(){ gcstep(1);let p=new pair(1,2);kfc();println(p.b) }"
fallback 'struct rec{a:int,b:string} fn main(){let p=new rec(1,"鸡");println(p.a)}'
fallback "$t struct outer{v:pair} fn main(){let p=new pair(1,2);let q=new outer(p);println(p.a+q.v.b)}"
echo 'PASS: constructor side effects, unused fields, scalar types, alias and mutation guards, nested records, KFC and counters.'

cat >"$tmp/trap.kun" <<'KUN'
struct point { x: int, y: int }
fn main() {
    let p = new point(9, 1 / 0)
    println(p.x)
}
KUN
for option in plain optimized; do
    set --
    if [ "$option" = optimized ]; then set -- -O; fi
    rc=0
    bin/kun run "$@" "$tmp/trap.kun" >"$tmp/out" 2>"$tmp/$option.err" || rc=$?
    test "$rc" = 70
    grep -q E0303 "$tmp/$option.err"
    test ! -s "$tmp/out"
done
cmp "$tmp/plain.err" "$tmp/optimized.err"
printf '%s\n' "$t fn main(){let p=new pair(1,false);println(p.a)}" >"$tmp/invalid.kun"
rc=0
bin/kun check -O "$tmp/invalid.kun" >"$tmp/out" 2>"$tmp/err" || rc=$?
test "$rc" = 65
grep -q E0503 "$tmp/err"
echo 'PASS: invalid field types are still rejected; errors evaluating unused scalar fields remain observable.'
