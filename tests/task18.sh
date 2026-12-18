#!/bin/sh
# Exercise real worker processes. Child branches always exit, never enter the
# parent's loop. The handshake creates two concurrent workers at most.
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
limit() { timeout -k 2s 25s "$@"; }

cat >"$tmp/workers.kun" <<'KUN'
import std.task

fn expect(fd: int, wanted: string) {
    match task.recv(fd) {
        Ok(value) => {
            if value != wanted { exit(80) }
        }
        Err(reason) => { println(reason); exit(81) }
    }
}

fn worker(channel: task_channel, spare: task_channel, state: ints, status: int) {
    task.close(channel.a)
    task.close(spare.a)
    task.close(spare.b)
    state[0] = status
    if task.fork() != -95 { exit(82) }
    if task.send(channel.b, "ready") != 5 { exit(83) }
    expect(channel.b, "鸡\0🐔")
    expect(channel.b, "next")
    if task.send(channel.b, "done") != 4 { exit(84) }
    if task.close(channel.b) != 0 { exit(85) }
    exit(state[0])
}

fn main() {
    let state = array(int, 1)
    state[0] = 42
    let first = task.pair()
    let second = task.pair()
    if first.a < 0 || second.a < 0 { exit(1) }
    let a = task.fork()
    if a < 0 { exit(2) }
    if a == 0 { worker(first, second, state, 17); exit(86) }
    let b = task.fork()
    if b < 0 {
        task.close(first.a)
        task.join(a)
        exit(3)
    }
    if b == 0 { worker(second, first, state, 23); exit(87) }
    task.close(first.b)
    task.close(second.b)
    // Neither child can terminate before the parent releases both.
    expect(first.a, "ready")
    expect(second.a, "ready")
    if a == b || task.try_join(a) != -11 || task.try_join(b) != -11 { exit(4) }
    if task.send(first.a, "鸡\0🐔") != 8 || task.send(second.a, "鸡\0🐔") != 8 { exit(5) }
    if task.send(first.a, "next") != 4 || task.send(second.a, "next") != 4 { exit(6) }
    expect(first.a, "done")
    expect(second.a, "done")
    expect(first.a, "")
    expect(second.a, "")
    if task.send(first.a, "closed") >= 0 { exit(7) }
    if task.join(b) != 23 || task.join(a) != 17 { exit(8) }
    if task.join(a) != -10 || task.try_join(b) != -10 { exit(9) }
    if state[0] != 42 { exit(10) }
    if task.close(first.a) != 0 || task.close(second.a) != 0 { exit(11) }
    println("joined")
}
KUN
cat >"$tmp/limits.kun" <<'KUN'
import std.task
fn main() {
    let slots = array(int, 64)
    let i = 0
    while i < 64 {
        let c = task.pair()
        if c.a < 0 || c.a == c.b { exit(12) }
        slots[i] = c.a
        slots[i + 1] = c.b
        i = i + 2
    }
    let full = task.pair()
    if full.a != -24 || full.b != -24 { exit(13) }
    i = 0
    while i < 64 {
        if task.close(slots[i]) != 0 { exit(14) }
        i = i + 1
    }
    let fresh = task.pair()
    if fresh.a < 0 || fresh.a == slots[0] { exit(15) }
    if task.close(slots[0]) != -9 || task.close(0) != -9 { exit(16) }
    if task.close(-1) != -9 || task.close(65536) != -9 { exit(17) }
    if task.send(slots[0], "stale") != -9 { exit(18) }
    match task.recv(slots[1]) {
        Ok(_) => exit(19)
        Err(reason) => { if reason == "" { exit(20) } }
    }
    let buf = array(byte, 65537)
    buf[65535] = byte(171)
    if task.send(fresh.b, "") != -22 { exit(21) }
    if task.send(fresh.b, freeze(buf, 65537)) != -90 { exit(22) }
    if task.send(fresh.b, freeze(buf, 65536)) != 65536 { exit(23) }
    match task.recv(fresh.a) {
        Ok(payload) => {
            if len(payload) != 65536 || int(payload[65535]) != 171 { exit(24) }
        }
        Err(_) => exit(25)
    }
    if task.close(fresh.a) != 0 || task.close(fresh.a) != -9 { exit(26) }
    if task.close(fresh.b) != 0 { exit(27) }
    if task.join(0) != -22 || task.try_join(-1) != -22 { exit(28) }
    if task.join(2147483647) != -10 || task.join(2147483648) != -22 { exit(29) }
    println("limits")
}
KUN
cat >"$tmp/reap.kun" <<'KUN'
import std.task
fn main() {
    let i = 0
    while i < 35 {
        let pid = task.fork()
        if pid == 0 { exit(255) }
        if pid < 0 || task.join(pid) != 255 { exit(30) }
        i = i + 1
    }
    println("reaped")
    read()
}
KUN
cat >"$tmp/debug.kun" <<'KUN'
import std.task
fn main() {
    if task.fork() != -95 { exit(31) }
    println("debug")
}
KUN

for n in workers limits; do
    limit bin/kun bytecode --checked "$tmp/$n.kun" "$tmp/$n.cvm"
    limit bin/kun build --checked "$tmp/$n.kun" "$tmp/$n"
    limit seed/egg-system "$tmp/$n.cvm" >"$tmp/$n.vm"
    limit "$tmp/$n" >"$tmp/$n.native"
    cmp "$tmp/$n.vm" "$tmp/$n.native"
done
test "$(cat "$tmp/workers.vm")" = joined
test "$(cat "$tmp/limits.vm")" = limits
limit bin/kun bytecode "$tmp/debug.kun" "$tmp/debug.cvm"
test "$(limit seed/egg-system --debug "$tmp/debug.cvm")" = debug
limit bin/kun bytecode "$tmp/reap.kun" "$tmp/reap.cvm"
# Keep the actual parent alive while inspecting its children in /proc.
limit python3 -I -B - "$tmp/reap.cvm" <<'PY'
from pathlib import Path
import subprocess
import sys

with subprocess.Popen(["seed/egg-system", sys.argv[1]], stdin=subprocess.PIPE,
                      stdout=subprocess.PIPE) as parent:
    try:
        assert parent.stdout.readline() == b"reaped\n"
        children = Path(f"/proc/{parent.pid}/task/{parent.pid}/children")
        assert children.read_bytes().strip() == b"", "unreaped workers"
    finally:
        parent.stdin.close()
        parent.wait(timeout=3)
    assert parent.returncode == 0
PY

cat >"$tmp/expected" <<'OUT'
鸡语言🐔
父进程统计 UTF-8 字节数 13
子进程统计 Unicode 码点数 4
OUT
limit bin/kun run examples/tasks.kun >"$tmp/demo"
cmp "$tmp/demo" "$tmp/expected"
printf '%s\n' 'PASS: std.task real concurrent workers, isolated memory, IPC boundaries, EOF, process reaping, VM/native and debugger guard.'
