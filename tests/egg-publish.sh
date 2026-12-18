#!/bin/sh
# Offline test: the only curl on the test path is a deterministic fixture.
set -eu
export LC_ALL=C
tools=$(CDPATH= cd -- "$(dirname -- "$0")/../libexec" && pwd)
publish=$tools/egg-publish
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' 0
trap 'exit 1' HUP INT TERM
cd "$tmp"
fail() { printf 'FAIL: egg-publish: %s\n' "$*" >&2; cat err >&2; exit 1; }
reject() {
    code=$1
    shift
    rc=0
    "$publish" "$@" >out 2>err || rc=$?
    [ "$rc" = "$code" ] || fail "$* expected $code, got $rc"
    [ ! -s out ] && [ -s err ] || fail "$* incorrect error streams"
}

mkdir -p stub 'demo project/src'
cat >stub/curl <<'CURL'
#!/bin/sh
set -eu
printf 'fetch\n' >>"$FETCH_LOG"
[ "$1" = -q ]
shift
proto=no
redir=no
glob=no
while [ $# -gt 0 ]; do
    case $1 in
        --proto) [ "$2" = '=https' ]; proto=yes; shift ;;
        --proto-redir) [ "$2" = '=https' ]; redir=yes; shift ;;
        --globoff) glob=yes ;;
        --connect-timeout|--max-time|--max-redirs|--max-filesize) shift ;;
        --fail|--silent|--show-error|--location) ;;
        --) shift; break ;;
        *) exit 42 ;;
    esac
    shift
done
[ "$proto:$redir:$glob" = yes:yes:yes ]
[ "$#" = 1 ] && [ "$1" = "$URL" ]
cat "$DOWNLOAD"
if [ "${BROKEN:-no}" = yes ]; then exit 22; fi
CURL
chmod +x stub/curl
export PATH="$PWD/stub:$PATH"
[ "$(command -v curl)" = "$PWD/stub/curl" ] || exit 1
export DOWNLOAD="$PWD/from file.egg" URL='https://example.invalid/packages/demo.egg?revision=7'
export FETCH_LOG="$PWD/fetch.log"
export EGG_REGISTRY="$PWD/private registry"
pkg='demo project'
manifest() {
    printf '[package]\nname = "%s"\nversion = "1.2.3"\nkind = "%s"\n' "$1" "$2" >"$pkg/Egg.toml"
}
manifest demo-kit lib
printf '[dependencies]\nbase = "^1.0.0"\n' >>"$pkg/Egg.toml"
# Source data is never evaluated as a shell script.
printf '#!/bin/sh\ntouch executed\n' >"$pkg/src/lib.kun"
chmod +x "$pkg/src/lib.kun"
"$tools/egg-archive" pack "$pkg" "$DOWNLOAD"
sha=$(sha256sum <"$DOWNLOAD")
sha=${sha%% *}
wrong=$(printf '%064d' 0)
printf 'demo-kit\t1.2.3\t%s\n' "$sha" >expected
"$publish" "$pkg" >out
cmp expected out
target="$EGG_REGISTRY/demo-kit/1.2.3.egg"
cmp "$target" "$DOWNLOAD"
"$publish" "$DOWNLOAD" "$sha" >out
cmp expected out
[ ! -e executed ] || fail 'package code executed'
printf 'changed\n' >"$pkg/src/lib.kun"
reject 73 "$pkg"
cmp "$target" "$DOWNLOAD"
reject 65 "$DOWNLOAD" "$wrong"
ln -s "$DOWNLOAD" link.egg
reject 65 link.egg
printf 'EGG1 corrupt\n' >bad.egg
reject 65 bad.egg

manifest tool bin
reject 65 "$pkg"
for name in local std chicken; do
    manifest "$name" lib
    reject 65 "$pkg"
done
manifest other lib
printf '[dependencies]\nbase = "path:../base"\n' >>"$pkg/Egg.toml"
reject 65 "$pkg"
manifest other lib
mv "$pkg/src/lib.kun" "$pkg/src/util.kun"
reject 65 "$pkg"
[ ! -e "$EGG_REGISTRY/other" ] || fail 'invalid metadata reached registry'

# Reject registry root, parent, package and leaf links, even dangling ones.
mkdir outside
ln -s outside redirect
EGG_REGISTRY="$PWD/redirect"
reject 65 "$DOWNLOAD"
EGG_REGISTRY="$PWD/redirect/reg"
reject 65 "$DOWNLOAD"
EGG_REGISTRY="$PWD/symlinks"
mkdir symlinks
ln -s ../outside symlinks/demo-kit
reject 65 "$DOWNLOAD"
rm symlinks/demo-kit
mkdir symlinks/demo-kit
ln -s "$DOWNLOAD" symlinks/demo-kit/1.2.3.egg
reject 65 "$DOWNLOAD"
rm symlinks/demo-kit/1.2.3.egg
ln -s "$PWD/outside/missing" symlinks/demo-kit/1.2.3.egg
reject 65 "$DOWNLOAD"
[ -z "$(ls -A outside)" ] || fail 'followed a registry symlink'

EGG_REGISTRY="$PWD/fetched"
reject 64 "$URL"
reject 64 "$URL" xyz
reject 64 http://example.invalid/demo.egg "$sha"
reject 64 "file://$DOWNLOAD" "$sha"
[ ! -e "$FETCH_LOG" ] || fail 'curl invoked on invalid request or local publication'
reject 65 "$URL" "$wrong"
BROKEN=yes reject 74 "$URL" "$sha"
[ ! -e "$EGG_REGISTRY" ] || fail 'failed download installed a package'
"$publish" "$URL" "$sha" >out
cmp expected out
cmp "$EGG_REGISTRY/demo-kit/1.2.3.egg" "$DOWNLOAD"
[ "$(wc -l <"$FETCH_LOG")" -eq 3 ] || fail 'unexpected transfer count'
printf '%s\n' 'PASS: immutable local Egg registry, validated manifests, exclusive names, safe paths, pinned HTTPS via offline curl fixture.'
