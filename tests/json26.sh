#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
cc -std=c11 -O2 -Wall -Wextra -Werror tests/json26.c seed/json24.c seed/kfc_heap.c -o "$tmp/guard"
"$tmp/guard"
export KUN_NATIVE_BACKEND=register
unset KUN_JSON_BACKEND
bin/kun build --checked --opt-stats tests/json26.kun "$tmp/read" 2>"$tmp/stats"
grep -Eq 'json_sites=[1-9][0-9]+' "$tmp/stats"
KUN_JSON_BACKEND=reference bin/kun build -O --checked tests/json26.kun "$tmp/original"
timeout 50 "$tmp/read" >"$tmp/fast"
timeout 50 "$tmp/original" >"$tmp/reference"
grep -qx OK "$tmp/fast"
cmp "$tmp/reference" "$tmp/fast"
echo 'PASS: nested JSON at/key/size/kind/text over changing records, live references and all seven KFC metrics.'
