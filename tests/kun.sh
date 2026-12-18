#!/bin/sh
# Run from the release root. Keep source paths, outputs and failures isolated.
set -eu
export LC_ALL=C
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' 0
trap 'exit 1' HUP INT TERM

fail() {
    printf 'FAIL: Kun: %s\n' "$*" >&2
    if [ -s "$tmp/err" ]; then cat "$tmp/err" >&2; fi
    exit 1
}

reject() {
    rc=0
    "$@" >"$tmp/stdout" 2>"$tmp/err" || rc=$?
    [ "$rc" -eq 65 ] || fail "$* returned $rc instead of 65"
    [ ! -s "$tmp/stdout" ] || fail "$* left partial output"
    [ -s "$tmp/err" ] || fail "$* omitted diagnostics"
}

root=$PWD
kun="$root/bin/kun"
chicken="$root/bin/chicken"
cd "$tmp"
"$kun" --version >version
grep -Fq '0.31.0' version || fail 'version'
"$kun" new 'small coop' >new.log
[ -s 'small coop/main.kun' ] || fail 'new project has no main.kun'
"$kun" check 'small coop/main.kun' >check.log

# Combine newlines, semicolons and a closing brace as statement boundaries.
src='small coop/compute numbers.kun'
cat >"$src" <<'KUN'
fn add(a: int, b: int) -> int { return a + b }
fn main() {
    let x = add(20, 22)
    println(x)
    println(20 - 3 * 4 + 10 / 2 % 3)
    println(float(x) / 4.0)
    println(!false || false && false)
    let nums = array(int, 3)
    let i = 0; let total = 0
    while i < 3 {
        nums[i] = i + 1
        total = total + nums[i]
        i = i + 1
    }
    nums = resize(nums, 5)
    nums[4] = x - total
    if nums[2] == 3 && total != 0 && x > total && i >= 3 && i <= 3 {
        println(nums[3] + nums[4])
    } else {
        println(999)
    }
    let bird = hen()
    kfc()
    println(alive(bird))
    println("小鸡")
}
KUN
printf '%s\n' 42 10 10.5 true 36 true '小鸡' >expected
"$kun" check "$src" >check.log
"$kun" run "$src" >vm
diff -u expected vm
"$chicken" run "$src" >alias
diff -u expected alias
app='small coop/native program'
"$kun" build "$src" "$app"
"$app" >native
diff -u expected native

# The canonical source must be independently consumable by Chicken.
pure='small coop/round trip.chh4'
"$kun" format "$src" >"$pure"
[ -s "$pure" ] || fail 'empty canonical source'
sed 's/🐓//g;s/🐔//g;s/🐤//g;s/🏀//g;s/[[:space:]]//g' "$pure" >remainder
if grep -q . remainder; then fail 'unexpected bytes in four-glyph source'; fi
"$chicken" run "$pure" >roundtrip
diff -u expected roundtrip

# A small trace checks source mapping without tracing a full collection.
printf 'fn main() {\n    println(40 + 2)\n}\n' >trace.kun
"$kun" trace trace.kun >traced 2>err
printf '42\n' >expected.trace
cmp expected.trace traced || fail 'trace changed program output'
grep -Fq 'trace.kun:2:' err || fail 'lost Kun trace location'

# Consecutive blank lines expose accidental use of generated HCL line numbers.
bad='small coop/type mismatch.kun'
cat >"$bad" <<'KUN'
fn main() {
    let n = 1


    n = 1.5
}
KUN
reject "$kun" check "$bad"
grep -Fq 'E0503' err || fail 'expected a typed assignment error'
grep -Fq 'type mismatch.kun:5:' err || fail 'lost original Kun line'

# Valid text before a syntax error must never escape as a partial artifact.
bad='small coop/broken syntax.kun'
cat >"$bad" <<'KUN'
fn main() {
    println(7)
    println(1 + )
}
KUN
reject "$kun" run "$bad"
reject "$kun" format "$bad"
cp "$app" before
reject "$kun" build --force "$bad" "$app"
cmp before "$app" || fail 'failed forced build replaced the previous executable'
printf '%s\n' 'PASS: Kun project, VM, native, trace, KFC, canonical round trip, source diagnostics and atomic failure.'
