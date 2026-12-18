#!/bin/sh
# No external hosts or ports. The TCP fixture uses an ephemeral loopback port.
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
limit() { timeout -k 2s 40s "$@"; }
printf '%s\n' '开始 信天翁' '开始 游隼' '完成 游隼' '完成 信天翁' '观测总数 5' >"$tmp/expect"
limit bin/kun run --checked examples/async.kun >"$tmp/vm"
limit bin/kun build examples/async.kun "$tmp/demo"
limit "$tmp/demo" >"$tmp/native"
limit bin/kun format examples/async.kun >"$tmp/demo.chh4"
limit bin/chicken run "$tmp/demo.chh4" >"$tmp/glyph"
for target in vm native glyph; do cmp "$tmp/expect" "$tmp/$target"; done

# The reader suspends first. If it blocked the whole loop, no writer could run.
printf '%s\n' '🐔' '已发送字节数 4' >"$tmp/network"
limit bin/kun run examples/async-network.kun >"$tmp/vm"
limit bin/kun build --checked examples/async-network.kun "$tmp/client"
limit "$tmp/client" >"$tmp/native"
cmp "$tmp/network" "$tmp/vm"
cmp "$tmp/network" "$tmp/native"

# No explicit import of std.async. The main entry is intentionally ordinary.
cat >"$tmp/state.kun" <<'KUN'
import std.string
import std.net
async fn show(letter: string, pid: int) -> string {
    let i = 0
    let word = string.concat(letter, "🐔")
    let bird = hen()
    let f: float = 0.5
    let valid = true
    let mark = byte(65)
    let amount = 12u
    while i < 3 {
        if os.pid() != pid { exit(1) }
        print(letter)
        i = i + 1
        yield
        gcstep(8)
        if string.len(word) != 2 || !alive(bird) || !valid { exit(2) }
        if f != 0.5 || int(mark) != 65 || amount != 12u { exit(3) }
    }
    return word
}
async fn sum(n: int) -> int {
    if n < 0 { return -1 }
    else if n == 0 { return 0 }
    else {
        let m = await sum(n-1)
        return m+n
    }
}
async fn second(x: int) -> int {
    return await sum(x)
}
async fn detached() {
    await async.sleep_ms(1)
    println("detached")
}
fn main() {
    let first = spawn show("A", os.pid())
    let second_job = spawn show("B", os.pid())
    let a = await first
    let b = await second_job
    let again = await first
    if a != "A🐔" || b != "B🐔" || a != again { exit(4) }
    println()
    let count = await second(5)
    println(count)
    let fd = net.listen(0)
    if fd < 3 { exit(5) }
    let start = async.now()
    let idle = await async.readable(fd, 12)
    if async.now() - start < 10 || idle != 0 { exit(6) }
    net.close(fd)
    let bad = await async.readable(fd, 0)
    if bad != -9 { exit(7) }
    await async.sleep_ms(0)
    spawn detached()
}
KUN
printf '%s\n' ABABAB 15 detached >"$tmp/state.expect"
limit bin/kun run --checked "$tmp/state.kun" >"$tmp/vm"
limit bin/kun build "$tmp/state.kun" "$tmp/state"
limit "$tmp/state" >"$tmp/native"
cmp "$tmp/state.expect" "$tmp/vm"
cmp "$tmp/state.expect" "$tmp/native"
printf '%s\n' 'PASS: Kun coroutine scheduling, nested and repeat awaits, timers, loopback readiness, KFC roots and VM/native/glyph parity.'

reject() {
    printf '%s\n' "$1" >"$tmp/reject.kun"
    rc=0
    limit bin/kun check "$tmp/reject.kun" >"$tmp/out" 2>"$tmp/err" || rc=$?
    if [ "$rc" -ne 65 ] || [ ! -s "$tmp/err" ] || grep -q Traceback "$tmp/err"; then
        cat "$tmp/err" >&2
        exit 1
    fi
}
reject 'async fn main() { await missing() }'
reject 'async fn main() { let a = 3; await a }'
reject 'async fn f() -> int { yield } async fn main() { await f() }'
reject 'async fn f() -> int { return "a" } async fn main() { await f() }'
reject 'async fn main(){ let n = await async.sleep_ms(1) }'
reject 'async fn f() { } async fn main() { let h = spawn f(); println(h) }'
reject 'async fn main() { let x = 0; if true { let y = 5 }; yield; x = y }'
reject 'async fn main() { await async.readable(1) }'
printf '%s\n' 'async fn main() { await async.sleep_ms(-1) }' >"$tmp/range.kun"
rc=0
limit bin/kun run "$tmp/range.kun" >"$tmp/out" 2>"$tmp/err" || rc=$?
test "$rc" -eq 70
grep -q 'invalid timeout' "$tmp/out"
python3 -I -B - <<'PY'
from pathlib import Path
import sys
sys.path.insert(0,str(Path("tools").resolve()))
from kun_async import lower_mapped
sync = 'fn f() { println("async fn main() { yield }") }\n// await x\n'
assert lower_mapped(sync)==(sync,[1,2])
lowered, lines = lower_mapped(sync+'async fn main() {\n    yield\n    println("resumed")\n}\n')
assert sync in lowered and len(lines)==len(lowered.splitlines())
assert [lines[i] for i,x in enumerate(lowered.splitlines()) if "resumed" in x]==[5]
PY
printf '%s\n' 'PASS: coroutine error handling, stale local guards, invalid timeouts and source line mapping.'
