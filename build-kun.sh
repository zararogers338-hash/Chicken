#!/bin/sh
# Rebuild the native Kun parser from canonical Chicken, preserving a checked
# human-readable source alongside it. Invoke after the Chicken tools exist.
set -eu
cd "$(dirname "$0")"
export LC_ALL=C
case ${1:-verify} in
    verify|--refresh) ;;
    *) echo 'usage: sh build-kun.sh [--refresh]' >&2; exit 64 ;;
esac
work=$(mktemp -d)
trap 'rm -rf "$work"' 0
trap 'exit 1' HUP INT TERM
cat src/kun-head.chh src/kun-lexer.chh src/kun-imports.chh src/kun-parser.chh src/kun-modules.chh src/kun-generics.chh src/kun-match.chh src/kun-containers.chh >"$work/kun.chh"
bin/chicken format "$work/kun.chh" >"$work/kun.chh4"
if [ "${1:-verify}" = verify ]; then
    cmp "$work/kun.chh4" src/kun-front.chh4
fi
if [ -r seed/egg-tool ] && command -v python3 >/dev/null && command -v as >/dev/null && command -v objcopy >/dev/null; then
    bin/chicken bytecode "$work/kun.chh4" "$work/front.cvm"
    python3 -I -B tools/kun_native.py seed/egg-tool "$work/front.cvm" >"$work/kun-front"
    chmod 755 "$work/kun-front"
else
    bin/chicken build "$work/kun.chh4" "$work/kun-front"
fi
sh build-kun-locations.sh
"$work/kun-front" <examples/add.kun >"$work/smoke.chh"
bin/kun-high <"$work/smoke.chh" >"$work/smoke.feed"
if [ "${1:-verify}" = --refresh ]; then
    cp "$work/kun.chh4" src/kun-front.chh4
fi
mv -f "$work/kun-front" bin/kun-front-core
# The binder is itself a Kun application, built by the new frontend.
bin/kun format src/kun-bind.kun >"$work/bind.chh4"
if [ "${1:-verify}" = --refresh ]; then
    cp "$work/bind.chh4" src/kun-bind.chh4
else
    cmp "$work/bind.chh4" src/kun-bind.chh4
fi
bin/chicken build --force src/kun-bind.chh4 bin/kun-bind
