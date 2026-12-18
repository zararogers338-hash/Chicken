#!/bin/sh
# Derive the source-aware Kun frontends from the shipped Chicken HCL compiler.
set -eu
cd "$(dirname "$0")"
export LC_ALL=C
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' 0
trap 'exit 1' HUP INT TERM

# Refuse to silently lose source mapping if the upstream lexer changes.
printf '%s\n' 'LABEL nt_comment' 'LOAD 0' 'LIT 35' 'EQ' 'JZ tokstart' 'LABEL eatcomment' >"$tmp/hook"
sed -n '/^LABEL nt_comment$/,/^LABEL eatcomment$/p' view/high.feed >"$tmp/found"
cmp "$tmp/hook" "$tmp/found"
[ -r view/kun-locations.feed ] && [ -s view/kun-locations.feed ] || exit 1
if command -v python3 >/dev/null; then
    python3 -I -B tools/kfc_elastic.py >"$tmp/profile.feed"
else
    # The Python-free bootstrap remains compatible with classic HCL.
    cp view/high.feed "$tmp/profile.feed"
fi
sed '/^LABEL nt_comment$/,/^LABEL eatcomment$/ {
    /^JZ tokstart$/r view/kun-locations.feed
}' "$tmp/profile.feed" >"$tmp/derived.feed"
grep -Fxq 'LABEL kun_coordinate' "$tmp/derived.feed"

for target in kun-high kun-high-checked; do
    case "$target" in
        kun-high) prefix=view/high-debug.feed ;;
        kun-high-checked) prefix=view/high-checked.feed ;;
    esac
    cat "$prefix" "$tmp/derived.feed" >"$tmp/combined.feed"
    bin/chicken-feed <"$tmp/combined.feed" >"$tmp/high.ch"
    bin/chickenc <"$tmp/high.ch" >"$tmp/high.cvm"
    if [ -r seed/egg-tool ] && command -v python3 >/dev/null && command -v as >/dev/null && command -v objcopy >/dev/null; then
        python3 -I -B tools/kun_native.py seed/egg-tool "$tmp/high.cvm" >"$tmp/$target"
    else
        bin/chicken-pack 3<seed/egg <"$tmp/high.cvm" >"$tmp/$target"
    fi
    chmod 755 "$tmp/$target"
done

# Both variants are complete before either is installed.
mv -f "$tmp/kun-high" bin/kun-high
mv -f "$tmp/kun-high-checked" bin/kun-high-checked
