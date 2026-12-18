#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
root=$PWD
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
mkdir "$tmp/鸟 类"
cd "$tmp/鸟 类"
export KUN18_BIRD='游隼🐔' KUN18_EMPTY='' KUN18_BIRD_FIRST='wrong'
unset KUN18_MISSING
cat > args.kun <<'KUN'
import std.os
fn value(r: Result<string, string>) -> string {
    match r {
        Ok(s) => return s
        Err(e) => { println(e); exit(71) }
    }
    return ""
}
fn absent(r: Result<string, string>) {
    match r {
        Err(_) => { }
        Ok(_) => exit(72)
    }
}
fn main() {
    if os.pid() <= 0 || os.argc() != 4 { exit(73) }
    if value(os.arg(0)) != "a b" || value(os.arg(1)) != "" { exit(74) }
    if value(os.arg(2)) != "--debug" || value(os.arg(3)) != "鹭" { exit(75) }
    absent(os.arg(4))
    absent(os.arg(-1))
    if value(os.env("KUN18_EMPTY")) != "" { exit(76) }
    if value(os.env("KUN18_BIRD")) != "游隼🐔" { exit(77) }
    absent(os.env("KUN18_MISSING"))
    absent(os.env("KUN18_BIR"))
    absent(os.env(""))
    absent(os.env("A=B"))
    absent(os.env("A\0B"))
    let start = os.monotonic_ms()
    if start < 0 || os.unix_ms() < 1000000000 { exit(78) }
    if os.sleep_ms(-1) >= 0 || os.sleep_ms(0) != 0 || os.sleep_ms(12) != 0 { exit(79) }
    if os.monotonic_ms() - start < 10 { exit(80) }
    println(value(os.cwd()))
}
KUN
kun="$root/bin/kun"
set -- 'a b' '' --debug 鹭
test "$("$kun" run --checked args.kun -- "$@")" = "$PWD"
"$kun" build args.kun ./app
test "$(./app "$@")" = "$PWD"
test "$("$kun" debug args.kun --continue -- "$@" 2>"$tmp/trace")" = "$PWD"
"$kun" bytecode args.kun args.cvm
test "$("$kun" run args.cvm -- "$@")" = "$PWD"
test "$("$root/bin/chicken-interpreter" "$@" 9<args.cvm)" = "$PWD"
"$kun" format args.kun >args.chh4
test "$("$root/bin/chicken" run args.chh4 -- "$@")" = "$PWD"
"$root/bin/egg" new --eggfile demo >/dev/null
cp args.kun demo/src/main.kun
(cd demo; test "$("$root/bin/egg" run -- "$@")" = "$PWD")
if "$kun" run args.kun misplaced >out 2>err; then exit 1; else test "$?" = 64; fi
grep -q 'separate program arguments' err
# Invalid non-channel descriptors and bad guest offsets remain VM faults.
printf 'LIT 1024\nLIT 0\nLIT 1\nFREADN\n' | "$root/bin/chicken-feed" | "$root/bin/chickenc" >invalid.cvm
if "$root/seed/egg-system" invalid.cvm 2>err; then exit 1; else test "$?" = 70; fi
printf 'LIT 1263861760\nLIT 4194303\nLIT 2\nFREADN\n' | "$root/bin/chicken-feed" | "$root/bin/chickenc" >bounds.cvm
if "$root/seed/egg-system" bounds.cvm 2>err; then exit 1; else test "$?" = 70; fi
printf '%s\n' 'PASS: std.os PID, argument forwarding, empty values, UTF-8, cwd, clocks, sleep, channel bounds, Egg, VM, nested and native.'
