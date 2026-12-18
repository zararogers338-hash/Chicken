#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
trap 'exit 1' INT TERM HUP
printf '%s\n' '游隼 13000.0 米' '信天翁 5000.0 米' '总航程 18000.0 米' >"$tmp/expected"
bin/kun run examples/flight/main.kun >"$tmp/plain"
bin/kun run --checked --opt-stats examples/flight/main.kun >"$tmp/opt" 2>"$tmp/stats"
test "$(grep -c 'Kun opt:' "$tmp/stats")" -ge 2
bin/kun build -O examples/flight/main.kun "$tmp/flight"
"$tmp/flight" >"$tmp/native"
bin/kun bytecode -O examples/flight/main.kun "$tmp/flight.cvm"
bin/kun run "$tmp/flight.cvm" >"$tmp/cvm"
for output in plain opt native cvm; do cmp "$tmp/expected" "$tmp/$output"; done
echo 'PASS: cross-module constrained methods, closures, early return, asynchronous tasks, IR and libm FFI in VM and native ELF.'

