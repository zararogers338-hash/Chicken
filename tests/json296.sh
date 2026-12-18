#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export KUN_CACHE_DIR="$tmp/cache" KUN_NATIVE_BACKEND=register
unset KUN_REFERENCE KUN_JSON_BACKEND KUN_JSON_BATCH KUN_GC_BACKEND
cc -O2 -std=c11 -Wall -Wextra -Werror tests/json296.c seed/json24.c seed/kfc_heap.c -o "$tmp/unit"
"$tmp/unit"
cc -O2 -std=c11 -Wall -Wextra -Werror tests/fragment296.c seed/kfc_heap.c -o "$tmp/fragments"
"$tmp/fragments"
cat >"$tmp/sample.kun" <<'KUN'
import std.json
import std.string
fn trial(held: json_doc, keep: Map<string, string>, samples: strs) {
    let expected = json.stringify(held)
    let sum = 0
    let i = 0
    while i < 400 {
        gcstep(33+i%73)
        let source = samples[(i*5)%37]
        match json.parse(source) {
            Ok(d) => {
                if json.stringify(d) != source { exit(25) }
                if json.stringify(held) != expected { exit(26) }
                if keep.get("value","") != expected { exit(27) }
                sum = sum+d.count
                if i%23 == 0 {
                    println(blocks()); println(cells()); println(arena()); println(peak())
                    println(swept()); println(cycles()); println(autos())
                }
            }
            Err(e) => { println(e); exit(1) }
        }
        i=i+1
    }
    println(sum)
}
fn main() {
    let src = "{\"k\":[\"kept\",{\"v\":12}]}"
    let keep = Map<string,string>()
    keep.put("value",src)
    let samples=array(string,37)
    let j=0
    while j<37 {
        samples[j]=string.concat("{\"a\":[\"羽\\u0000\",",string.concat(string.from_int(j),"],\"tags\":{\"ok\":true}}"))
        j=j+1
    }
    match json.parse(src) {
        Ok(d) => trial(d,keep,samples)
        Err(e) => exit(2)
    }
}
KUN
bin/kun build --b29 --opt-stats "$tmp/sample.kun" "$tmp/app" 2>"$tmp/stat" || { cat "$tmp/stat"; exit 1; }
grep -Eq 'json_batch_sites=[1-9]' "$tmp/stat"
KUN_JSON_BATCH=off bin/kun build --b29 --opt-stats "$tmp/sample.kun" "$tmp/old" 2>"$tmp/stat"
grep -Eq 'json_batch_sites=0 ' "$tmp/stat"
"$tmp/app" >"$tmp/fast"
"$tmp/old" >"$tmp/slow"
cmp "$tmp/fast" "$tmp/slow"
echo 'PASS: 400 changing JSON calls, retained document/map/strings and all seven KFC counters.'
