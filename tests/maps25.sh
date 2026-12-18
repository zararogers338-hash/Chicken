#!/bin/sh
# All programs and test data are local and private to this test process.
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
export KUN_CACHE_DIR="$tmp/cache"
export KUN_NATIVE_BACKEND=register

compare() {
    base=$1; src=$2; shift 2
    bin/kun build --opt-stats "$@" "$src" "$tmp/$base" 2>"$tmp/$base.stats" ||
        { cat "$tmp/$base.stats" >&2; exit 1; }
    bin/kun bytecode -O "$@" "$src" "$tmp/$base.cvm"
    nv=0; vm=0
    timeout 30 "$tmp/$base" >"$tmp/$base.out" 2>"$tmp/$base.err" || nv=$?
    timeout 30 seed/egg-system "$tmp/$base.cvm" >"$tmp/$base.vm" 2>"$tmp/$base.vmerr" || vm=$?
    test "$nv" = "$vm"
    cmp "$tmp/$base.out" "$tmp/$base.vm"
    cmp "$tmp/$base.err" "$tmp/$base.vmerr"
    test "$nv" = "$expected"
}

expected=0
printf '262\nOK\n' >"$tmp/gold"
compare maps tests/maps25.kun
grep -Eq 'map_updates=[1-9]' "$tmp/maps.stats"
cmp "$tmp/gold" "$tmp/maps.out"
compare checked tests/maps25.kun --checked
cmp "$tmp/gold" "$tmp/checked.out"
echo 'PASS: dynamic keys, single-probe updates, collisions, growth, aliases, binary keys, tombstones, KFC and checked execution.'

cat >"$tmp/other.kun" <<'KUN'
fn effect(value: int) -> int { print("E"); return value }
fn main() {
    let x = Map<string,int>()
    let y = Map<string,int>()
    let a = "a"
    let b = "b"
    x.put(a, 42)
    y.put(a, 5)
    x.put(a, y.get(a, 8) + 3)
    x.put(b, x.get(a, 4) + 1)
    x.put(b, x.get(b, effect(4)) * effect(2))
    println(x.get(a, -1))
    println(x.get(b, -1))
}
KUN
compare other "$tmp/other.kun"
grep -Eq 'map_updates=0([^0-9]|$)' "$tmp/other.stats"
printf 'EE8\n18\n' >"$tmp/gold"
cmp "$tmp/gold" "$tmp/other.out"
expected=70
cat >"$tmp/overflow.kun" <<'KUN'
fn main() {
    let m = Map<string, int>()
    let key = "x"
    m.put(key, int(9223372036854775807u))
    m.put(key, m.get(key, 0) + 1)
    println("bad")
}
KUN
compare overflow "$tmp/overflow.kun"
grep -Eq 'map_updates=[1-9]' "$tmp/overflow.stats"
grep -q E0313 "$tmp/overflow.err"
test ! -s "$tmp/overflow.out"
cat >"$tmp/wrap.kun" <<'KUN'
fn main() {
    let m = Map<string, uint>()
    let k = "x"
    m.put(k, 18446744073709551615u)
    m.put(k, m.get(k, 0u) + 1u)
    println(m.get(k, 99u))
}
KUN
compare checked_wrap "$tmp/wrap.kun" --checked
expected=0
compare wrap "$tmp/wrap.kun"
test "$(cat "$tmp/wrap.out")" = 0
echo 'PASS: different receivers, distinct keys, effects and numeric overflow preserve VM order and diagnostics.'

# A hint from a previous map must be harmless after the same guest addresses
# have been reused for a table with a different key, slot and capacity.
cat >"$tmp/reuse.c" <<'C'
#include <assert.h>
#include "collection24.c"
enum { Q=FIRST, DATA=Q+20, KEYS=DATA+20, TAGS=KEYS+20, A=TAGS+20, B=A+10 };
static cell m[HEAP];
static void init(unsigned cap) {
    m[0]=100128; m[Q]=5; m[Q+1]=DATA; m[Q+2]=0;
    m[Q+3]=KEYS; m[Q+4]=TAGS; m[Q+5]=0;
    m[KEYS]=m[TAGS]=m[DATA]=cap;
    for (int j=1;j<=16;j++) m[TAGS+j]=0;
    m[A]=m[B]=1; m[A+1]='a'; m[B+1]='i';
}
static cell call(unsigned op, cell k, cell v, cell rhs) {
    cell args[4]={Q,k,v,rhs};
    assert(kun24_collection(m,args,op));
    return args[0];
}
int main(void) {
    init(16);
    call(MAP_PUT,B,99,0);
    assert(call(MAP_GET,B,0,0)==99);
    init(8);
    call(MAP_PUT,A,100,0);
    assert(call(MAP_GET,B,71,0)==71);
    call(MAP_PUT,B,23,0);
    assert(call(MAP_GET,B,71,0)==23);
    init(8);
    call(MAP_PUT,B,200,0);
    assert(call(MAP_GET,A,73,0)==73);
    call(MAP_IADD,A,4,3);
    assert(call(MAP_GET,A,73,0)==7);
    assert(call(MAP_GET,B,73,0)==200);
    cell args[4]={Q,B,0,INT64_MAX};
    assert(!kun24_collection(m,args,MAP_IADD));
    assert(m[Q+2]==2 && call(MAP_GET,B,0,0)==200 && args[0]==Q);
    m[Q+4]=HEAP;
    assert(!kun24_collection(m,args,MAP_IADD));
    m[Q+4]=TAGS; m[TAGS]=HEAP;
    assert(!kun24_collection(m,args,MAP_IADD));
}
C
cc -std=c11 -Wall -Wextra -Werror -O2 -Iseed "$tmp/reuse.c" seed/kfc_heap.c -o "$tmp/reuse"
"$tmp/reuse"
echo 'PASS: validated slot hints across guest address reuse, capacity changes and guarded fallback before mutation.'
