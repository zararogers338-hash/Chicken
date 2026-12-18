#!/bin/sh
# Kun numeric contracts. Do not turn a compile failure into a domain-test pass.
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d "${TMPDIR:-/tmp}/kun-numeric.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
trap 'exit 130' INT
trap 'exit 143' HUP TERM

cat >"$tmp/numeric.kun" <<'KUN'
import std.random
import std.math

fn require(ok: bool) {
    if !ok { exit(91) }
}

fn near(x: float, y: float) {
    require(math.abs(x - y) < 0.000000000001 * math.max(1.0, math.abs(y)))
}

fn main() {
    let mode = read()
    let rng = random.new(42)
    // Only invoked on the independently compiled executable below.
    if mode == 65u { println(math.sqrt(-1.0)) }
    if mode == 66u { println(math.log(0.0)) }
    if mode == 67u { println(math.pow(-2.0, 0.5)) }
    if mode == 68u { println(math.powi(0.0, -1)) }
    if mode == 69u { println(math.exp(710.0)) }
    if mode == 70u { println(math.sin(1000001.0)) }
    if mode == 71u { println(math.tan(math.pi() / 2.0)) }
    if mode == 72u { println(random.int(rng, 5, 5)) }
    if mode == 73u { println(random.int(rng, -9223372036854775808, 9223372036854775807i)) }

    if mode == 74u { println(math.atan2(0.0, 0.0)) }

    near(math.hypot(3.0, -4.0), 5.0)
    near(math.hypot(math.exp(500.0), 0.0) / math.exp(500.0), 1.0)
    near(math.atan(1.0), math.pi() / 4.0)
    near(math.atan2(-1.0, -1.0), -0.75 * math.pi())
    near(math.atan2(2.0, 0.0), math.pi() / 2.0)
    near(math.sigmoid(-1000.0), 0.0)
    near(math.sigmoid(1000.0), 1.0)
    near(math.sigmoid(0.0), 0.5)
    near(math.tanh(1.0), 0.7615941559557649)
    near(math.tanh(-0.25), -0.2449186624037091)
    near(math.tanh(0.000000000000001) * float(1000000000000000i), 1.0)

    near(math.abs(-3.5), 3.5)
    near(math.min(2.0, -3.0), -3.0)
    near(math.floor(-2.1), -3.0)
    near(math.ceil(-2.1), -2.0)
    near(math.round(-2.5), -3.0)
    near(math.round(2.5), 3.0)
    near(math.sqrt(2.0), 1.414213562373095)
    near(math.exp(1.0), math.e())
    near(math.log(math.e()), 1.0)
    near(math.log2(1024.0), 10.0)
    near(math.log10(0.001), -3.0)
    near(math.pow(9.0, 0.5), 3.0)
    near(math.pow(-2.0, 3.0), -8.0)
    near(math.powi(2.0, -3), 0.125)
    near(math.powi(-1.0, -9223372036854775808), 1.0)
    near(math.powi(0.0, 0), 1.0)
    // The two immediate binary64 neighbors of one have different spacings.
    let huge = 9007199254740992i
    let below = 1.0 - 1.0 / float(huge)
    let above = 1.0 + 2.0 / float(huge)
    near(math.powi(below, 0 - huge), math.e())
    near(math.pow(below, 0.0 - float(huge)), math.e())
    near(math.powi(below, huge), 1.0 / math.e())
    near(math.powi(above, huge / 2), math.e())
    near(math.pow(above, 0.0 - float(huge / 2)), 1.0 / math.e())
    near(math.powi(0.0 - below, 0 - huge - 1), 0.0 - math.e())
    near(math.log(math.exp(700.0)), 700.0)
    near(math.sqrt(math.exp(-600.0)) / math.exp(-300.0), 1.0)
    require(math.exp(-745.0) > 0.0 && math.exp(-746.0) == 0.0)
    near(math.sin(math.pi() / 6.0), 0.5)
    near(math.cos(-1.0), 0.5403023058681398)
    near(math.sin(1000000.0), -0.349993502171293)
    near(math.tan(math.pi() / 4.0), 1.0)

    require(random.next(rng) == 2027382)
    // The second raw draw is outside this width's accepted region.
    require(random.int(rng, 0, 1073741824) == 551494036)
    require(random.int(rng, 9223372036854775806i, 9223372036854775807i) == 9223372036854775806i)
    let left = random.new(-9223372036854775808)
    let right = random.new(-9223372036854775808)
    let i = 0
    while i < 128 {
        let v = random.float(left)
        require(v == random.float(right) && v >= 0.0 && v < 1.0)
        let k = random.int(left, -5, 7)
        require(k == random.int(right, -5, 7) && k >= -5 && k < 7)
        i = i + 1
    }
    near(random.normal(random.new(42)), -0.03916664560080266)
    let a = array(int, 8)
    i = 0
    while i < len(a) {
        a[i] = i
        i = i + 1
    }
    random.shuffle(random.new(42), a)
    random.shuffle(random.new(0), array(int, 0))
    i = 0
    while i < len(a) {
        print(a[i])
        i = i + 1
    }
    println()
}
KUN

printf '%s\n' 20617435 >"$tmp/expected"
bin/kun run --checked "$tmp/numeric.kun" </dev/null >"$tmp/vm"
cmp "$tmp/expected" "$tmp/vm"
bin/kun build --checked "$tmp/numeric.kun" "$tmp/program"
"$tmp/program" </dev/null >"$tmp/native"
cmp "$tmp/vm" "$tmp/native"
for mode in A B C D E F G H I J; do
    rc=0
    printf '%s' "$mode" | "$tmp/program" >"$tmp/out" || rc=$?
    [ "$rc" -eq 65 ] || { echo "FAIL: numeric domain $mode returned $rc" >&2; exit 1; }
done

# std.random pulls in math for Box-Muller without a user import of std.math.
cat >"$tmp/alone.kun" <<'KUN'
import std.random
fn main() {
    println(random.normal(random.new(42)) < 0.0)
}
KUN
[ "$(bin/kun run "$tmp/alone.kun")" = true ]
printf '%s\n' 'PASS: Kun math domains, binary64 approximations, deterministic sampling, rejection and shuffle.'
