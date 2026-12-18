#!/bin/sh
# Refresh or verify the KFC runtime embedded in the standalone HCL compiler.
# Runtime and embedding logic both execute in Chicken. No host compiler.
set -eu
cd "$(dirname "$0")"
export LC_ALL=C
mode=${1:---check}
case "$mode" in --check|--write) ;; *) echo 'usage: sh rebuild-kfc.sh [--check|--write]' >&2; exit 64 ;; esac
t=$(mktemp -d)
trap 'rm -rf "$t"' 0
trap 'exit 1' HUP INT TERM
mkdir -p "$t/view" "$t/src" "$t/examples" "$t/stdlib"
bin/chicken-feed <view/kfc-embed.feed >"$t/src/kfc-embed.ch"
bin/chickenc <"$t/src/kfc-embed.ch" >"$t/embed.cvm"
cat view/kfc-roots.feed view/kfc-heap.feed view/kfc-mark.feed >"$t/runtime.feed"
seed/egg "$t/embed.cvm" <"$t/runtime.feed" >"$t/image.feed"
grep -Fxq '# BEGIN generated KFC image' view/high.feed
{
    sed '/^# BEGIN generated KFC image$/,$d' view/high.feed
    printf '%s\n' '# BEGIN generated KFC image' 'LABEL kfc_image'
    cat "$t/image.feed"
    printf '%s\n' 'RET' '# END generated KFC image'
} >"$t/view/high.feed"
bin/chicken-feed <"$t/view/high.feed" >"$t/src/high.ch"
bin/chickenc <"$t/src/high.ch" >"$t/new-high.cvm"
bin/chicken-feed <view/aviary.feed >"$t/stdlib/aviary.ch"
cat view/aviary-tests.feed view/aviary.feed >"$t/aviary-test.feed"
bin/chicken-feed <"$t/aviary-test.feed" >"$t/examples/aviary-tests.ch"
for name in src/kfc-embed.ch view/high.feed src/high.ch stdlib/aviary.ch examples/aviary-tests.ch; do
    case "$mode" in
        --check) cmp "$t/$name" "$name" ;;
        --write) cp "$t/$name" "$name" ;;
    esac
done
printf '%s\n' 'PASS: KFC runtime image, Aviary library and four-glyph HCL sources agree.'
