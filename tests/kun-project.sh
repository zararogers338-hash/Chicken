#!/bin/sh
# A loose multi-file project: no manifest, cache, installed packages or registry.
set -eu
export LC_ALL=C
cd "$(dirname "$0")/.."
kun=$PWD/bin/kun
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' 0
trap 'exit 1' HUP INT TERM
mkdir -p "$tmp/source tree/foo"
cd "$tmp"
reject() {
    expected=$1; detail=$2; shift 2
    rc=0
    "$kun" "$@" >out 2>err || rc=$?
    if [ "$rc" != "$expected" ] || [ -s out ] || ! grep -Fq "$detail" err; then
        cat err >&2
        printf 'FAIL: kun %s returned %s, expected %s and %s\n' "$*" "$rc" "$expected" "$detail" >&2
        exit 1
    fi
}

# Run from outside the source tree. The nested unit imports a bare path
# relative to the entry directory; all three units have private helper().
d='source tree'
entry=$d/main.kun
cat >"$entry" <<'KUN'
import local.foo.bar as b
import foo.bar as again
import base
fn helper(x: int) -> int { return x - 2 }
fn main() {
    println(helper(b.run(10)) + again.run(2) + base.add(10))
}
KUN
cat >"$d/foo/bar.kun" <<'KUN'
import base
fn helper(x: int) -> int { return x * 2 }
pub fn run(x: int) -> int {
    return base.add(helper(x))
}
KUN
cat >"$d/base.kun" <<'KUN'
fn helper(x: int) -> int { return x + 1 }
pub fn add(x: int) -> int { return helper(x) }
KUN
[ "$("$kun" run "$entry")" = 35 ]
printf 'keep\n' >app
reject 73 'already exists' build "$entry" app
[ "$(cat app)" = keep ]
"$kun" build --checked --force "$entry" app
[ "$(./app)" = 35 ]
cp app before

# Formatting retains imports as typed externs. A separately compiled public
# dependency without main supplies the symbol when the two CHO1s are linked.
printf 'import base\nfn main() { println(base.add(41)) }\n' >"$d/thin.kun"
"$kun" format "$d/thin.kun" >thin.chh4
"$kun" object thin.chh4 thin.cho
"$kun" object "$d/base.kun" base.cho
reject 65 'LINK 3' link missing.cvm thin.cho
[ ! -e missing.cvm ]
"$kun" link linked.cvm thin.cho base.cho
[ "$("$kun" run linked.cvm)" = 42 ]

printf 'import foo.bar\nfn main() { println(bar.helper(1)) }\n' >"$d/private.kun"
reject 65 "private.kun:2:25: Kun E0703" check "$d/private.kun"
grep -Fq "does not export 'helper'" err
printf 'import local.foo.bar\nfn main() { println(bar.run(10)) }\n' >"$entry"
# Forced publication still cannot target a transitive source or a hard link to it.
cp "$d/base.kun" original
ln "$d/base.kun" indirect.cho
reject 73 '' build --force "$entry" "$d/base.kun"
reject 73 '' object --force "$entry" indirect.cho
cmp original "$d/base.kun"
cmp original indirect.cho
printf 'import local.foo.bar\npub fn add(x: int) -> int {return x}\n' >"$d/base.kun"
reject 65 'module cycle:' check "$entry"
printf 'pub fn add(x: int) -> int {\n    return false\n}\n' >"$d/base.kun"
reject 65 'base.kun:2:12: Kun E0503' build --force "$entry" app
cmp before app
grep -Fq 'return false' err

# The trap is two modules below the entry. Check every physical source site.
printf 'pub fn add(x: int) -> int {\n    return x / 0\n}\n' >"$d/base.kun"
reject 70 'base.kun:2:14: Kun E0303' run "$entry"
reject 70 'Kun call stack:' trace "$entry"
grep -Fq 'base.kun:2:14)' err
grep -Fq 'foo/bar.kun:4:12)' err
grep -Fq 'main.kun:2:21)' err
if grep -Eq ' at 12000002:14' err; then cat err >&2; exit 1; fi
printf 'pub fn sub(x: uint) -> uint { return x - 1u }\n' >"$d/base.kun"
printf 'import base\nfn main() { println(base.sub(0u)) }\n' >"$entry"
[ "$("$kun" run "$entry")" = 18446744073709551615 ]
reject 70 'base.kun:1:40: Kun E0308' run --checked "$entry"
printf '%s\n' 'PASS: bare Kun project, aliases, private names, cycles, source positions, CHO1 linkage and safe replacement.'
