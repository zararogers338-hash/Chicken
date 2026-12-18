#!/bin/sh
# The native parser only. No resolver, dependency discovery or linking.
set -eu
cd "$(dirname "$0")/.."
export LC_ALL=C
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' 0
trap 'exit 1' HUP INT TERM
fail() { printf 'FAIL: Kun module parser: %s\n' "$*" >&2; exit 1; }
reject() {
    rc=0
    printf '%s\n' "$1" | bin/kun-front >"$tmp/out" 2>"$tmp/err" || rc=$?
    if [ "$rc" != 65 ] || ! grep -q '^Chicken E0601 at ' "$tmp/err" ||
       ! grep -Fq "$2" "$tmp/err"; then
        cat "$tmp/err" >&2
        fail "expected $2 for $1"
    fi
}

# None of the imported files have to exist at this phase. Preserve physical
# positions even inside a nested expression and a discarded statement call.
cat >"$tmp/unit.kun" <<'KUN'
/* import fake */
import helper
import local.foo.bar as util
import local.math as arithmetic
pub fn sub(x: int, y: int) -> int {
    return util.sub(helper.a(x), y)
}
export fn write(value: string) { helper.show(value) }
pub fn zero() {}
fn main() { println(arithmetic.add(1,2)) }
KUN
bin/kun-front <"$tmp/unit.kun" >"$tmp/unit"
cat >"$tmp/expected" <<'RECORDS'
(typed)
@import helper helper 2 8
@import util local.foo.bar 3 8
@import arithmetic local.math 4 8
@ref util sub 6 17
@ref helper a 6 28
@export sub 5 8 int int int
@ref helper show 8 41
@export write 8 11 unit string
@export zero 9 8 unit
@ref arithmetic add 10 32
RECORDS
awk '
    NR==1 || /^@/ {print}
    /^@ref / && (before != "call" || prev != "#" $4 ":" $5) {exit 1}
    {before=prev; prev=$0}
' "$tmp/unit" >"$tmp/actual" || fail 'reference lost its callee marker'
cmp "$tmp/expected" "$tmp/actual"

# Comments are not metadata. Comments between path components do not become
# filename bytes. A user module can coexist with a bundled import.
cat >"$tmp/paths.kun" <<'KUN'
import mylib /* x */ . bar; import std.math
import local.subsystem.thing as t
// export fn no()
fn main() {
    println("@import fake fake 1 1")
    println(math.sqrt(4.0))
    println(bar.g(t.x()))
}
KUN
bin/kun-front <"$tmp/paths.kun" >"$tmp/paths"
grep '^@' "$tmp/paths" >"$tmp/actual"
printf '%s\n' '@import bar mylib.bar 1 8' '@import t local.subsystem.thing 2 8' \
    '@ref bar g 7 17' '@ref t x 7 21' >"$tmp/expected"
cmp "$tmp/expected" "$tmp/actual"
grep -Fxq math_sqrt "$tmp/paths"

# Ordinary 0.14 input is still a pure typed stream with no metadata lines.
printf '%s\n' 'import std.math; import std.math' 'fn main() { println("__egg_name"); println(math.pi()) }' |
    bin/kun-front >"$tmp/plain"
if grep -q '^@' "$tmp/plain"; then fail 'unexpected module records'; fi
grep -Fxq math_pi "$tmp/plain"

reject 'import local' 'expected a module'
reject 'import local.' 'expected an identifier'
reject 'import .abc' 'expected an identifier'
reject 'import foo..bar' 'expected an identifier'
reject 'import foo as' 'expected an identifier'
reject 'import foo as 123' 'expected an identifier'
reject 'import foo as as' 'expected a name'
reject 'import foo as
fn main() {}' 'on this import line'
reject 'import foo as bar as baz' 'end an import'
reject 'import std.unknown' 'unknown bundled module'
reject 'import local.math' 'reserved module alias'
reject 'import foo as csv' 'reserved module alias'
reject 'import foo as std' 'reserved module alias'
reject 'import foo as fn' 'reserved module alias'
reject 'import x
fn main() { y.foo() }' 'module not imported'
reject 'fn main() {}
import helper' 'put imports before'
reject 'pub struct example { x: int }' 'expected fn'
reject 'export fn __egg_x() {}' '__egg_ prefix'
reject 'fn main() { let __egg_1 = 0 }' '__egg_ prefix'
reject 'import helper as __egg_mod' '__egg_ prefix'
printf '%s\n' 'PASS: native Kun import paths, aliases, visibility records, call positions and reserved identifiers.'
