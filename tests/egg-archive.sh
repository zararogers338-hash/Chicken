#!/bin/sh
# Exercise EGG1 independently of dependency resolution or manifest parsing.
set -eu
export LC_ALL=C
archive=$(CDPATH= cd -- "$(dirname -- "$0")/../libexec" && pwd)/egg-archive
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' 0
trap 'exit 1' HUP INT TERM
cd "$tmp"
fail() { printf 'FAIL: egg-archive: %s\n' "$*" >&2; cat err >&2; exit 1; }
reject() {
    code=$1
    shift
    rc=0
    "$archive" "$@" >out 2>err || rc=$?
    [ "$rc" -eq "$code" ] || fail "$* expected $code, got $rc"
    [ -s err ] && [ ! -s out ] || fail "$* missing diagnostic or partial output"
}
not_created() {
    [ ! -e "$1" ] && [ ! -L "$1" ] || fail "unexpected output $1"
}

src='small project'
mkdir -p "$src/src/math" "$src/tests" "$src/build" "$src/.cache"
printf 'name = "demo"\nversion = "1.0.0"\n' >"$src/Egg.toml"
printf 'fn main() { println("小鸡") }\r\n' >"$src/src/main.kun"
printf 'fn _answer() -> int { return 42 }' >"$src/src/math/_util2.kun"
printf 'END\n0 src/fake.kun\n\n' >"$src/README.md"
: >"$src/LICENSE"
: >"$src/tests/check.kun"
printf 'ignored\n' >"$src/Egg.lock"
printf 'ignored\n' >"$src/build/program"
printf 'ignored\n' >"$src/.cache/cache"
printf '#!/bin/sh\ntouch unexpected\n' >"$src/install.sh"
chmod +x "$src/install.sh" "$src/src/main.kun"
"$archive" pack "$src/./" 'one file.egg'
chmod -x "$src/src/main.kun"
touch -t 200012311159 "$src/Egg.toml"
printf 'changed\n' >"$src/Egg.lock"
"$archive" pack "$PWD/$src" two.egg
cmp 'one file.egg' two.egg
"$archive" unpack 'one file.egg' 'new tree'
for path in Egg.toml README.md LICENSE src/main.kun src/math/_util2.kun tests/check.kun; do
    cmp "$src/$path" "new tree/$path"
    [ ! -x "new tree/$path" ] || fail 'executable mode leaked'
done
for path in Egg.lock .cache build install.sh src/fake.kun; do not_created "new tree/$path"; done
not_created unexpected
"$archive" pack 'new tree' repacked.egg
cmp two.egg repacked.egg

# Publication never replaces a file, merges a directory, or follows a symlink.
printf 'old\n' >keep
reject 73 pack "$src" keep
[ "$(cat keep)" = old ] || fail 'existing output overwritten'
mkdir existing
reject 73 unpack two.egg existing
not_created existing/Egg.toml
ln -s absent dangling
reject 73 pack "$src" dangling
reject 73 unpack two.egg dangling
not_created absent
ln -s two.egg linked.egg
reject 65 unpack linked.egg badtree
ln -s "$src" indirect
reject 65 pack indirect/./ bad.egg

# Reject links and non-source entries inside either included tree.
mkdir -p invalid/src invalid/tests
cp "$src/Egg.toml" invalid/
reject 65 pack invalid bad.egg
: >invalid/src/a.kun
ln -s ../Egg.toml invalid/src/b.kun
reject 65 pack invalid bad.egg
rm invalid/src/b.kun
ln -s ../src invalid/tests/mirror
reject 65 pack invalid bad.egg
rm invalid/tests/mirror
mkfifo invalid/src/data.kun
reject 65 pack invalid bad.egg
rm invalid/src/data.kun
for name in tool.sh 'bad name.kun' Foo.kun 1.kun abcdefghijklmnopqrstuvwxy.kun; do
    : >"invalid/src/$name"
    reject 65 pack invalid bad.egg
    rm "invalid/src/$name"
done
printf '\355\240\200' >invalid/src/a.kun
reject 65 pack invalid bad.egg
printf '\000' >invalid/src/a.kun
reject 65 pack invalid bad.egg
printf '%0131072d' 0 >invalid/src/a.kun
"$archive" pack invalid boundary.egg
printf '1' >>invalid/src/a.kun
reject 65 pack invalid bad.egg
not_created bad.egg

# Recompute checksums to ensure the untrusted record parser itself rejects
# crafted input. No shell evaluation or directory traversal is permitted.
malformed() {
    printf '%b' "$1" >body
    hash=$(sha256sum <body)
    { printf 'EGG1 %s\n' "${hash%% *}"; cat body; } >hostile.egg
    reject 65 unpack hostile.egg badtree
    not_created badtree
}
manifest='1 Egg.toml\nx\n'
valid='1 src/a.kun\ny\n'
malformed '1 src/a.kun\ny\nEND\n'
malformed "${manifest}END\n"
malformed "$manifest$valid${valid}END\n"
malformed "$manifest${valid}1 src/_first.kun\nx\nEND\n"
malformed "$manifest${valid}END\nextra\n"
malformed "$manifest${valid}END"
malformed "$manifest${valid}1 tests/../../escaped.kun\nx\nEND\n"
malformed "$manifest${valid}1 src/b.kun\n\\000\nEND\n"
malformed "$manifest${valid}1 src/b.kun\n\\377\nEND\n"
malformed "${manifest}9 src/a.kun\nx\nEND\n"
malformed "${manifest}01 src/a.kun\nx\nEND\n"
malformed "${manifest}999999999999999999999999 src/a.kun\nx\nEND\n"
malformed "${manifest}1 src/a.kun\nxy\nEND\n"
for name in 'src/../escaped.kun' 'src//x.kun' 'src/./x.kun' 'src/a;touch unexpected.kun' \
    'src/$(touch unexpected).kun' 'src/x.kun/child.kun' 'Egg.lock' 'install.sh' /absolute.kun; do
    malformed "${manifest}1 $name\nx\n${valid}END\n"
done
not_created escaped.kun
not_created unexpected
head -c -1 two.egg >short.egg
reject 65 unpack short.egg badtree
sed 's/answer/ANSWEr/' two.egg >changed.egg
reject 65 unpack changed.egg badtree
not_created badtree
[ -z "$(find . -name '.egg-archive.*' -print -quit)" ] || fail 'staging directory left behind'
printf '%s\n' 'PASS: EGG1 deterministic UTF-8 snapshots, round-trip, exclusions, limits, integrity, path confinement and no clobber.'
