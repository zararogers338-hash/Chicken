#!/bin/sh
# Nominal enum ownership, exhaustive match and typed Option / Result.
set -eu
cd "$(dirname "$0")/.."
export LC_ALL=C
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' 0
trap 'exit 1' HUP INT TERM
cat >"$tmp/types" <<'KUN'
enum State { Idle, Value(int), Failed(string) }
enum Nest { Empty, Bird(ch), Broken(string), Data(ints) }
enum East { Same }
enum West { Same }
KUN
cat "$tmp/types" >"$tmp/good.kun"
cat >>"$tmp/good.kun" <<'KUN'
fn observe(counter: ints) -> State {
    counter[0] = counter[0] + 1
    return Value(42)
}
fn option(flag: bool) -> Option<int> {
    if flag { return Some(1) }
    return None
}
fn result(ok: bool) -> Result<int, string> {
    if ok { return Ok(7) }
    return Err("oops")
}
fn nested(ok: bool) -> Option<Result<int, string>> {
    if ok { return Some(Ok(11)) }
    return Some(Err("nested"))
}
fn show(value: Option<Result<int, string>>) {
    match value {
        Some(inner) => {
            kfc()
            match inner {
                Ok(v) => println(v)
                Err(v) => println(v)
            }
        }
        None => println("empty")
    }
}

fn main() {
    gcstep(1)
    kfc()
    // A unit variant allocates only its record, never inactive payload objects.
    let start = blocks()
    let empty = Nest.Empty
    kfc()
    if blocks() != start + 1 || live() != 0 { exit(81) }
    match empty {
        Bird(_) => exit(82)
        _ => println("cold")
    }
    let bird = Nest.Bird(hen())
    kfc()
    match bird {
        Bird(h) => { if !alive(h) || live() != 1 { exit(83) } }
        _ => exit(84)
    }
    // Fall through the first case. The subject must be evaluated once and
    // the arm-local binder must not replace the outer variable of the same name.
    let count = array(int, 1)
    let v = 77
    match observe(count) {
        Idle => println(0),
        State.Value(v) => { println(v) }
        Failed(e) => println(e)
    }
    if count[0] != 1 || v != 77 { exit(85) }
    match State.Failed("鸡") {
        State.Failed(message) => { kfc(); println(message) }
        _ => exit(86)
    }
    match East.Same { East.Same => println("east") }
    match West.Same { West.Same => println("west") }
    match option(true) { Some(n) => println(n), None => exit(87) }
    match option(false) { Some(_) => exit(88), None => println("none") }
    match result(true) { Ok(a) => println(a), Err(b) => exit(89) }
    match result(false) { Ok(a) => exit(90), Err(b) => println(b) }
    show(nested(true))
    show(nested(false))
    let nothing: Option<Result<int, string>> = None
    show(nothing)
}
KUN
printf '%s\n' cold 42 鸡 east west 1 none 7 oops 11 nested empty >"$tmp/expected"
bin/kun run --checked "$tmp/good.kun" >"$tmp/vm"
bin/kun build "$tmp/good.kun" "$tmp/native"
"$tmp/native" >"$tmp/aot"
bin/kun format "$tmp/good.kun" >"$tmp/good.chh4"
bin/chicken run "$tmp/good.chh4" >"$tmp/glyphs"
for mode in vm aot glyphs; do cmp "$tmp/expected" "$tmp/$mode"; done

reject() {
    cat "$tmp/types" >"$tmp/bad.kun"
    printf 'fn main() { %s }\n' "$2" >>"$tmp/bad.kun"
    rc=0
    bin/kun check "$tmp/bad.kun" >"$tmp/out" 2>"$tmp/err" || rc=$?
    if [ "$rc" != 65 ] || [ -s "$tmp/out" ] || ! grep -Fq "Kun $1" "$tmp/err"; then
        printf 'FAIL: expected Kun %s, exit 65 for %s\n' "$1" "$2" >&2
        cat "$tmp/err" >&2
        exit 1
    fi
}
reject E0825 'match Idle { Idle => println(1), State.Idle => println(2), _ => println(3) }'
reject E0826 'match Idle { Idle => println(1), Empty => println(2), _ => println(3) }'
reject E0827 'match Idle { Idle => println(1), Value(_) => println(2) }'
reject E0825 'match Idle { Idle => println(1), _ => println(2), Failed(_) => println(3) }'
reject E0824 'match Idle { _ => println(2), Idle => println(1) }'
reject E0823 'match Idle { Value => println(1), _ => println(2) }'
reject E0101 'match Value(1) { Value(x) => println(x), _ => println(0) }; println(x)'
reject E0101 'match Value(1) { Value(x) => println(x), _ => println(x) }'
reject E0821 'let bad = Same'
reject E0821 'let bad = East.Failed("no")'
reject E0823 'let bad = Idle(1)'
reject E0503 'let bad: State = Value("bad")'
reject E0503 'let bad: Option<int> = Some("bad")'
reject E0503 'let bad: Result<int, string> = Err(1)'
reject E0826 'let x: Option<int> = None; match x { Some(_) => println(1), Err(_) => println(2) }'
reject E0826 'match Idle { Empty => println(1), _ => println(0) }'
printf '%s\n' 'PASS: Kun enums, nominal matches, single evaluation, binder scope, checked payloads, nested Option/Result and KFC.'
