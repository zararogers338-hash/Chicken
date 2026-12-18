#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
export KUN_NATIVE_BACKEND=register
unset KUN_JSON_BACKEND
cc -std=c11 -O2 -Wall -Wextra -Werror tests/json25.c seed/json24.c seed/kfc_heap.c -o "$tmp/guards"
"$tmp/guards"
bin/kun build --checked --opt-stats tests/json25.kun "$tmp/native" 2>"$tmp/stats"
grep -Eq 'json_sites=[1-9][0-9]*' "$tmp/stats"
KUN_JSON_BACKEND=reference bin/kun build --checked --opt-stats tests/json25.kun "$tmp/reference" 2>"$tmp/old"
grep -Eq 'json_sites=0([^0-9]|$)' "$tmp/old"
timeout 40 "$tmp/native" >"$tmp/new"
timeout 40 "$tmp/reference" >"$tmp/before"
grep -qx OK "$tmp/new"
cmp "$tmp/new" "$tmp/before"
printf '%s\n' 'PASS: 1626 changing JSON inputs, live nested documents, explicit and automatic collection and all seven KFC counters match the reference.'
