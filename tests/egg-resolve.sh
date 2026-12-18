#!/usr/bin/env bash
# Test the resolver in isolation. No network or global cache is used.
set -euo pipefail
export LC_ALL=C
cd "$(dirname "$0")/.."
tools=$PWD/libexec
work=$(mktemp -d "${TMPDIR:-/tmp}/egg-resolve.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP
export EGG_REGISTRY="$work/registry"
mkdir -p "$EGG_REGISTRY"
app="$work/project space"
fail() { echo "FAIL: egg-resolve $*" >&2; cat "$work/err" >&2; exit 1; }
: >"$work/err"
package() {
    local dir=$1 name=$2 ver=$3 type=$4
    shift 4
    mkdir -p "$dir/src"
    printf 'fn value() -> int { return 1 }\n' >"$dir/src/lib.kun"
    {
        printf '[package]\nname = "%s"\nversion = "%s"\nkind = "%s"\n' "$name" "$ver" "$type"
        printf '[dependencies]\n'
        while (( $# )); do printf '%s = "%s"\n' "$1" "$2"; shift 2; done
    } >"$dir/Egg.toml"
}
project() { package "$app" demo 0.1.0 bin "$@"; }
publish() {
    local dir="$work/build $1"
    mkdir -p "$EGG_REGISTRY/$1"
    package "$dir" "$1" "$2" lib "${@:3}"
    "$tools/egg-archive" pack "$dir" "$EGG_REGISTRY/$1/$2.egg"
}
resolve() { "$tools/egg-resolve" "$app" "$1" >"$work/out"; }
reject() {
    local rc=0
    "$tools/egg-resolve" "$app" "$1" >"$work/out" 2>"$work/err" || rc=$?
    [[ $rc == 65 && ! -s $work/out ]] || fail "$1 accepted $2 (status $rc)"
}
versions() {
    cut -f1,2 "$work/out" | tr '\t' ' ' >"$work/versions"
    printf '%s\n' "$@" >"$work/want"
    cmp "$work/versions" "$work/want" || fail 'unexpected selected versions'
}
snapshot() {
    (cd "$app" && find Egg.lock .egg/deps -type f -print0 | sort -z | xargs -0 sha256sum)
}
unchanged() { snapshot >"$work/after"; cmp "$work/before" "$work/after" || fail 'prior solution changed'; }

# Manifest syntax, stable version grammar and package aliases.
project
reject locked 'missing lock'
mkdir -p "$app/.egg/deps/stray"
printf 'keep\n' >"$app/.egg/deps/stray/value"
reject normal 'unmanaged snapshot without lock'
grep -qx keep "$app/.egg/deps/stray/value"
mv "$app/.egg/deps/stray" "$work/stray"
resolve normal
[[ ! -s $work/out && -f $app/Egg.lock && -d $app/.egg/deps ]] || fail 'empty graph'
for req in 01.2.3 1.2 1.2.3-alpha 1.2.3+local '^1.0' '~' 'path:' '>=2.0.0'; do
    project beta "$req"
    reject normal "$req"
done
for key in local std chicken; do
    project "$key" '*'
    reject normal 'reserved dependency'
done
project two-words '*' two_words '*'
reject normal 'normalized import collision'
project liba '*' liba 1.0.0
reject normal 'duplicate dependency'
project liba '^1.0.0'
printf 'broken\n' >>"$app/Egg.toml"
reject normal 'invalid syntax'

# Independent ranges plus a diamond where the newest candidate is impossible.
publish alpha 1.0.0 common '^1.0.0'
publish alpha 1.1.0 common '^2.0.0'
publish beta 1.0.0 common '~1.2.0'
publish common 1.2.3
publish common 1.10.0
publish common 2.0.0
project alpha '^1.0.0' beta '=1.0.0'
resolve normal
versions 'alpha 1.0.0' 'beta 1.0.0' 'common 1.2.3'
snapshot >"$work/before"
project beta '=1.0.0' alpha '^1.0.0'
printf '# reordering and comments are immaterial\n' >>"$app/Egg.toml"
resolve locked
unchanged
mv "$EGG_REGISTRY" "$work/offline"
resolve locked
unchanged
mv "$work/offline" "$EGG_REGISTRY"
mv "$app/.egg/deps" "$work/removed"
resolve locked
unchanged

# Refuse a replaced registry file even with an intact cached copy.
cp "$EGG_REGISTRY/alpha/1.0.0.egg" "$work/copy"
printf x >>"$EGG_REGISTRY/alpha/1.0.0.egg"
reject normal 'changed archive'
unchanged
mv "$work/copy" "$EGG_REGISTRY/alpha/1.0.0.egg"
printf x >>"$app/.egg/deps/common/src/lib.kun"
reject locked 'modified source snapshot'
reject update 'uncommitted source edits'
mv "$app/.egg/deps/common" "$work/tampered"
resolve update
unchanged
echo keep >"$app/.egg/deps/common/.local"
reject normal 'unmanaged hidden file'
grep -qx keep "$app/.egg/deps/common/.local"
mv "$app/.egg/deps/common/.local" "$work/hidden"
ln -s "$work" "$app/.egg/deps/.link"
reject update 'unmanaged symlink'
unlink "$app/.egg/deps/.link"
project alpha 1.1.0 beta 1.0.0
reject locked 'manifest drift'
reject normal 'irreconcilable ranges'
unchanged
publish loop_a 1.0.0 loop_b '*'
publish loop_b 1.0.0 loop_a '*'
project loop_a '*'
reject normal 'cycle'
unchanged
publish badpkg 1.0.0 local_lib 'path:../private'
project badpkg '*'
reject normal 'path in registry'
unchanged

# New versions do not float until update. Numeric order and 0.x rules matter.
project common '^1.0.0'
resolve normal
versions 'common 1.10.0'
publish common 1.11.0
resolve normal
versions 'common 1.10.0'
resolve update
versions 'common 1.11.0'
publish early 0.0.1
publish early 0.0.2
publish early 0.2.0
publish early 0.2.11
publish early 0.3.0
project early '^0.0.1'
resolve normal
versions 'early 0.0.1'
project early '^0.2.0'
resolve normal
versions 'early 0.2.11'
project early '~0.0.1'
resolve normal
versions 'early 0.0.2'

# Local dependencies resolve from their declaring directory, not the snapshot.
package "$work/local libs/right" right 1.5.0 lib
package "$work/local libs/left" left 0.9.0 lib right path:../right
project left 'path:../local libs/left'
resolve normal
versions 'left 0.9.0' 'right 1.5.0'
snapshot >"$work/before"
printf '// edited\n' >>"$work/local libs/right/src/lib.kun"
reject locked 'local content drift'
reject normal 'unrequested local refresh'
unchanged
resolve update
cmp "$work/local libs/right/src/lib.kun" "$app/.egg/deps/right/src/lib.kun"
resolve locked
snapshot >"$work/before"
project left '*'
reject normal 'a local snapshot cannot stand in for an absent registry package'
unchanged
project left 'path:../local libs/left'
package "$work/local libs/right" right 1.5.0 lib left path:../left
reject update 'nested local cycle'
unchanged
printf '%s\n' 'PASS: Egg semver, global backtracking, deterministic lock, path and registry integrity, offline recovery and rollback.'
