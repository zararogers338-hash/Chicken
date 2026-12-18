#!/bin/sh
# Verify native demo, debug VM, checked canonical code and Kun self-interpreter.
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
cat >"$tmp/recover.expected" <<'OUT'
绿头鸭：跳过无效值，invalid integer
白鹭：未记录
信天翁 小计 5
有效鸟种 2
观测总数 10
OUT
printf '%s\n' '游隼' '除数不能为零' 42 21 >"$tmp/generics.expected"
for n in generics recover; do
    "bin/$n" >"$tmp/elf"
    bin/kun run "examples/$n.kun" >"$tmp/vm"
    bin/chicken run --checked "examples/$n.chh4" >"$tmp/pure"
    bin/kun-front <"examples/$n.kun" >"$tmp/hcl"
    bin/kun-high <"$tmp/hcl" >"$tmp/app.feed"
    cat view/aviary.feed >>"$tmp/app.feed"
    bin/chicken-feed <"$tmp/app.feed" >"$tmp/app.ch"
    bin/chickenc <"$tmp/app.ch" >"$tmp/app.cvm"
    bin/chicken-interpreter 9<"$tmp/app.cvm" >"$tmp/nested"
    for engine in elf vm pure nested; do cmp "$tmp/$n.expected" "$tmp/$engine"; done
done
printf '%s\n' 'PASS: recovery demo and generic record demo agree on native, VM, canonical and self-interpreter.'
