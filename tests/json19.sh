#!/bin/sh
# Exercise the shipped compiler, public import and both native and VM paths.
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 1' HUP INT TERM

printf '%s\n' 'json-ok' >"$tmp/ok"
bin/kun run --checked tests/json19.kun >"$tmp/checked"
cmp "$tmp/ok" "$tmp/checked"
bin/kun build tests/json19.kun "$tmp/json"
"$tmp/json" >"$tmp/native"
cmp "$tmp/ok" "$tmp/native"

cat >"$tmp/expected" <<'OUT'
游隼
2
{"bird":"\u6e38\u96bc","counts":[3,2],"seen":true}
OUT
bin/kun format examples/json.kun >"$tmp/demo.chh4"
bin/chicken run "$tmp/demo.chh4" >"$tmp/demo"
cmp "$tmp/expected" "$tmp/demo"
printf '%s\n' 'PASS: std.json nested access, strict numbers, UTF-8, escapes, duplicate keys, builders, limits, GC and four-glyph replay.'
