#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
root=$PWD
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
trap 'exit 1' HUP INT TERM
export KUN_CACHE_DIR="$work/cache"
cc -std=c11 -O3 -ffp-contract=off -fno-tree-vectorize -Wall -Wextra -Werror -pthread \
    tests/kernels27.c seed/kernels27.c -lm -o "$work/inner"
"$work/inner"
bin/kun run examples/fit27.kun >"$work/fit"
printf '第 0 天的拟合数量 5.0\n每天增加 2.0\n第 3 天的预测数量 11.0\n' >"$work/answer"
cmp "$work/fit" "$work/answer"
cd "$work"
cat >maths.kun <<'KUN'
import std.num
import chicken.ml

fn require(r: Result<float, string>) -> float {
    match r {
        Ok(x) => return x
        Err(e) => { println(e); exit(40) }
    }
    return 0.0
}

fn reject(r: Result<float, string>) {
    match r {
        Ok(x) => { println(x); exit(41) }
        Err(e) => { if len(e) == 0 { exit(42) } }
    }
}

fn discard(h: int) {
    if num.close(h) != 0 { println(num.error()); exit(43) }
}

fn first(h: int) -> float {
    let y = require(num.get(h, 0, 0))
    discard(h)
    return y
}

fn main() {
    if num.memory() != 0 || num.threads(33) >= 0 || num.threads(0) >= 0 { exit(44) }
    if num.zeros(0, 5) >= 0 || num.full(-1, 1, 1.0) >= 0 || num.ones(67108865, 1) >= 0 { exit(45) }
    if num.zeros(int(4294967297u), 1) >= 0 || num.zeros(65536, 65536) >= 0 { exit(46) }
    if num_request(1, array(byte, 31)) >= 0 || num_request(29, array(byte, 32)) >= 0 { exit(47) }
    let a = num.arange(2, 3, 1.0, 1.0)
    if a < 1 || num.size(a) != 6 || num.rows(a) != 2 || num.cols(a) != 3 || num.memory() != 48 { exit(48) }
    reject(num.get(a, -1, 0))
    reject(num.get(a, 2, 0))
    reject(num.get(a, 0, 3))
    if num.set(a, 0, int(4294967296u), 1.0) != -1 { exit(50) }
    let b = num.transpose(a)
    if num.rows(b) != 3 || num.cols(b) != 2 || require(num.get(b, 1, 1)) != 5.0 { exit(51) }
    let c = num.matmul(a, b)
    if require(num.get(c, 0, 0)) != 14.0 || require(num.get(c, 0, 1)) != 32.0 || require(num.get(c, 1, 1)) != 77.0 { exit(52) }
    if num.matmul(a, a) != -1 || num.add(a, b) != -1 || num.hstack(a, b) != -1 { exit(53) }
    reject(num.dot(a, b))
    if require(num.dot(a, a)) != 91.0 || require(num.sum(a)) != 21.0 || require(num.mean(a)) != 3.5 { exit(54) }
    if require(num.min(a)) != 1.0 || require(num.max(a)) != 6.0 { exit(55) }
    if num.reshape(a, 2, 4) >= 0 { exit(56) }
    let d = num.reshape(a, 3, 2)
    if num.set(d, 0, 0, -3.125) != 0 || require(num.get(a, 0, 0)) != 1.0 { exit(57) }
    if first(num.copy(d)) != -3.125 || first(num.affine(d, 2.0, 0.25)) != -6.0 { exit(58) }
    if first(num.add(d, d)) != -6.25 || first(num.sub(d, b)) != -4.125 || first(num.mul(d, b)) != -3.125 { exit(59) }
    if first(num.scale(d, 2.0)) != -6.25 || first(num.div(d, d)) != 1.0 { exit(60) }
    let z = num.zeros(2, 3)
    if num.div(a, z) != -1 || len(num.error()) < 1 { exit(61) }
    discard(z)
    discard(c)
    discard(b)
    discard(d)
    discard(a)
    if num.rows(a) != -1 || num.close(a) >= 0 || num.memory() != 0 { exit(62) }
    let eye = num.eye(2)
    let swap = num.zeros(2, 2)
    num.set(swap, 1, 0, 1.0)
    num.set(swap, 0, 1, 1.0)
    let result = num.solve(swap, eye)
    if require(num.get(result, 0, 1)) != 1.0 || require(num.get(result, 1, 1)) != 0.0 { exit(63) }
    num.set(swap, 1, 0, 0.0)
    if num.solve(swap, eye) >= 0 || len(num.error()) < 1 { exit(64) }
    discard(swap)
    discard(eye)
    discard(result)
    let sample = ml.zeros(3, 1367)
    sample.data[0] = -0.125
    sample.data[2048] = 2.25
    sample.data[4100] = 0.0625
    let h = num.from_floats(sample.data, 3, 1367)
    if h < 1 || require(num.sum(h)) != 2.1875 { exit(65) }
    let target = array(float, 4101)
    if num.copy_to(h, target) != 0 || target[0] != -0.125 || target[2048] != 2.25 || target[4100] != 0.0625 { exit(66) }
    if num.copy_to(h, array(float, 4)) >= 0 || num.from_floats(target, 1, 3) >= 0 { exit(67) }
    discard(h)
    let many = array(int, 256)
    let i = 0
    while i < 256 {
        many[i] = num.ones(1, 1)
        if many[i] < 1 { exit(68) }
        i = i + 1
    }
    if num.ones(1, 1) >= 0 { exit(69) }
    i = 0
    while i < 256 { discard(many[i]); i = i + 1 }
    let mode = num.simd(false)
    if mode != 1 || num.lanes() != 1 || num.threads(1) != 1 { exit(70) }
    let x = num.arange(1, 131079, -1.0, 0.125)
    let serial = require(num.dot(x, x))
    let supported = num.simd(true)
    if supported != 1 && supported != 4 { exit(71) }
    let limit = num.threads(4)
    if limit < 1 || limit > 4 || limit > num.cores() { exit(72) }
    if require(num.dot(x, x)) != serial || num.workers() < 1 || num.workers() > limit { exit(73) }
    if num.set(x, 0, 131070, 0.0) != 0 || num.div(x, x) >= 0 { exit(74) }
    discard(x)
    if num.memory() != 0 { exit(75) }
    println("OK")
}
KUN
"$root/bin/kun" run --checked maths.kun >vm || { rc=$?; cat vm >&2; echo "num VM failed $rc" >&2; exit "$rc"; }
grep -Fxq OK vm
"$root/bin/kun" build -O --checked maths.kun native
./native >result
cmp vm result
"$root/bin/kun" build maths.kun plain
./plain >result
cmp vm result
cat >fork.kun <<'KUN'
import std.num
import std.task

fn valid(h: int) {
    match num.sum(h) {
        Ok(x) => { if x != 150000.0 { exit(48) } }
        Err(e) => { println(e); exit(49) }
    }
}

fn main() {
    let requested = num.threads(4)
    let h = num.ones(150000, 1)
    let i = 0
    while i < 6 {
        valid(h)
        let pid = task.fork()
        if pid == 0 {
            if num.rows(h) >= 0 { exit(51) }
            let child = num.ones(150000, 1)
            valid(child)
            num.close(child)
            exit(0)
        }
        if pid < 1 || task.join(pid) != 0 { exit(52) }
        valid(h)
        if num.threads(1) != 1 { exit(53) }
        valid(h)
        if num.workers() != 1 || num.threads(4) != requested { exit(54) }
        i = i + 1
    }
    valid(h)
    num.close(h)
    println("OK")
}
KUN
timeout 20 "$root/bin/kun" run fork.kun >vm
grep -Fxq OK vm
"$root/bin/kun" build -O fork.kun threaded
timeout 20 ./threaded >result
cmp vm result
echo 'PASS: pool lifecycle across fork, child handle isolation, single-thread reset and process exit.'
echo 'PASS: Float64 array ownership, shape checks, solve, transfers, ML bridge, SIMD and multi-worker parity across VM, CHN2 and CHN3.'
