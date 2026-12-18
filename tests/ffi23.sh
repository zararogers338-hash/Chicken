#!/bin/sh
# Test only the system math library and two freshly built trusted fixtures.
set -eu
cd "$(dirname "$0")/.."
root=$PWD
kun="$root/bin/kun"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
cd "$tmp"
limit(){ timeout -k 2s 45s "$@"; }
set -- -std=c11 -O2 -fPIC -Wall -Wextra -Werror -shared
cc "$@" "$root/examples/ffi-birds.c" -o birds.so
cat > tests.c <<'C'
#include <stdint.h>
#include <string.h>
#include <math.h>

#define EXPORT(fn,sig) const char kun_ffi_sig_##fn[] = sig
EXPORT(identity,"(i64)->i64");
int64_t identity(int64_t v) { return v; }
EXPORT(tiny,"(i32)->i32");
int32_t tiny(int32_t v) { return v; }
EXPORT(scale,"(f32)->f32");
float scale(float x) { return x * 2; }
EXPORT(real,"(f64)->f64");
double real(double x) { return x; }
EXPORT(bad_number,"()->f64");
double bad_number(void) { return INFINITY; }
EXPORT(mixed,"(str,i32,i64,f32,f64)->f64");
double mixed(const char *s, int32_t a, int64_t b, float c, double d) {
    return (double)strlen(s) + a + b + c + d;
}
EXPORT(join_len,"(str,str)->i64");
int64_t join_len(const char *x, const char *y) { return strlen(x)+strlen(y); }
EXPORT(long_args,"(i64,i64,i64,i64,i64,i64,i64,i64,i64,i64,i64,i64,i64,i64,i64,i64)->i64");
int64_t long_args(int64_t a,int64_t b,int64_t c,int64_t d,int64_t e,int64_t f,int64_t g,int64_t h,
                  int64_t i,int64_t j,int64_t k,int64_t l,int64_t m,int64_t n,int64_t o,int64_t p) {
    return a+b+c+d+e+f+g+h+i+j+k+l+m+n+o+p;
}
static int64_t counter;
EXPORT(tick,"()->void");
void tick(void) { ++counter; }
EXPORT(ticks,"()->i64");
int64_t ticks(void) { return counter; }
int64_t unmarked(void) { return 0; }
EXPORT(wrong_kind,"()->i64");
const int64_t wrong_kind=1;
EXPORT(missing,"()->i64");
EXPORT(badptr,"()->str");
const char *badptr(void) { return "x"; }
C
cc "$@" tests.c -o '测试 插件.so'
test "$(limit "$kun" run "$root/examples/ffi.kun")" = '5.0'
printf '%s\n' '总质量 43.5 克' '标签占用 10 字节' >expected
limit "$kun" run --checked "$root/examples/ffi-birds.kun" >vm
cmp expected vm
limit "$kun" format "$root/examples/ffi-birds.kun" >birds.chh4
limit "$root/bin/chicken" run birds.chh4 >glyph
cmp expected glyph

cat > trial.kun <<'KUN'
import std.ffi
import std.task

fn require(ok: bool, code: int) {
    if !ok {
        print(code)
        print(" ")
        println(ffi.error())
        exit(93)
    }
}
fn number(r: Result<int, string>) -> int {
    match r {
        Ok(n) => return n
        Err(why) => { println(why); exit(94) }
    }
    return 0
}
fn real(r: Result<float, string>) -> float {
    match r {
        Ok(n) => return n
        Err(why) => { println(why); exit(95) }
    }
    return 0.0
}
fn rejected(r: Result<int, string>) {
    match r {
        Ok(_) => exit(96)
        Err(why) => require(len(why) > 0, 97)
    }
}
fn bad_real(r: Result<float, string>) {
    match r {
        Ok(_) => exit(98)
        Err(why) => require(len(why) > 0, 99)
    }
}

fn verify_numbers(h: int) {
    let i = ffi.bind(h, "identity", "(i64)->i64")
    require(i > 0, 1)
    let low = -9223372036854775808
    let high = int(9223372036854775807u)
    require(ffi.arg_int(i, 1, low) == 0, 2)
    require(number(ffi.call_int(i)) == low, 3)
    require(ffi.arg_int(i, 1, high) == 0, 4)
    require(number(ffi.call_int(i)) == high, 5)
    rejected(ffi.call_int(i))
    require(ffi.release(i) == 0, 6)
    rejected(ffi.call_int(i))
    let small = ffi.bind(h, "tiny", "(i32)->i32")
    require(small > 0 && small != i, 7)
    require(ffi.arg_int(small, 1, low) < 0, 8)
    require(ffi.arg_int(small, 1, -2147483648) == 0, 9)
    require(number(ffi.call_int(small)) == -2147483648, 10)
    require(ffi.release(small) == 0, 11)
    let f = ffi.bind(h, "scale", "(f32)->f32")
    require(ffi.arg_float(f, 1, -1.25) == 0, 12)
    require(real(ffi.call_float(f)) == -2.5, 13)
    require(ffi.release(f) == 0, 14)
    let g = ffi.bind(h, "real", "(f64)->f64")
    require(ffi.arg_float(g, 1, -0.1) == 0, 15)
    require(real(ffi.call_float(g)) == -0.1, 16)
    require(ffi.release(g) == 0, 17)
    let n = ffi.bind(h, "bad_number", "()->f64")
    bad_real(ffi.call_float(n))
    require(ffi.release(n) == 0, 18)
    let many = ffi.bind(h, "long_args", "(i64,i64,i64,i64,i64,i64,i64,i64,i64,i64,i64,i64,i64,i64,i64,i64)->i64")
    require(many > 0, 19)
    let pos = 1
    while pos <= 16 {
        require(ffi.arg_int(many, pos, pos) == 0, 20)
        pos = pos + 1
    }
    require(number(ffi.call_int(many)) == 136, 21)
    require(ffi.release(many) == 0, 22)
}

fn verify_text(h: int) {
    let f = ffi.bind(h, "mixed", "(str,i32,i64,f32,f64)->f64")
    require(f > 0, 23)
    require(ffi.arg_text(f, 1, "鸡\0蛋") < 0, 24)
    let bytes_value = array(byte, 1)
    bytes_value[0] = byte(255)
    require(ffi.arg_text(f, 1, freeze(bytes_value, 1)) < 0, 25)
    require(ffi.arg_text(f, 1, "ignored") == 0, 26)
    require(ffi.arg_text(f, 1, "鸡🐔") == 0, 27)
    require(ffi.arg_int(f, 2, -2) == 0, 28)
    require(ffi.arg_int(f, 3, 42) == 0, 29)
    require(ffi.arg_float(f, 4, 0.5) == 0, 30)
    require(ffi.arg_float(f, 5, 0.25) == 0, 31)
    gcstep(1)
    require(real(ffi.call_float(f)) == 47.75, 32)
    bad_real(ffi.call_float(f))
    require(ffi.close(h) < 0, 33)
    require(ffi.release(f) == 0, 34)
    let both = ffi.bind(h, "join_len", "(str,str)->i64")
    require(ffi.arg_text(both, 2, "abc") == 0, 35)
    require(ffi.arg_int(both, 1, 2) < 0, 36)
    require(ffi.arg_text(both, 1, "") == 0, 37)
    rejected(ffi.call_int(both))
    require(ffi.arg_text(both, 0, "") < 0, 38)
    require(ffi.arg_text(both, 3, "") < 0, 39)
    require(ffi.arg_text(both, 1, "") == 0, 40)
    require(ffi.arg_text(both, 2, "abc") == 0, 41)
    require(number(ffi.call_int(both)) == 3, 42)
    require(ffi.arg_text(both, 1, "x") == 0, 43)
    require(ffi.reset(both) == 0, 44)
    require(ffi.arg_text(both, 2, "y") == 0, 45)
    rejected(ffi.call_int(both))
    require(ffi.release(both) == 0 && ffi.release(both) < 0, 46)
}

fn verify_void(h: int) {
    let inc = ffi.bind(h, "tick", "()->void")
    let read_count = ffi.bind(h, "ticks", "()->i64")
    require(inc > 0 && read_count > 0, 47)
    rejected(ffi.call_int(inc))
    require(number(ffi.call_int(read_count)) == 0, 48)
    require(number(ffi.call_void(inc)) == 0, 49)
    require(number(ffi.call_int(read_count)) == 1, 50)
    let pid = task.fork()
    if pid == 0 {
        if ffi.release(inc) >= 0 { exit(80) }
        if ffi.open("libm.so.6") >= 0 { exit(81) }
        exit(0)
    }
    require(pid > 0 && task.join(pid) == 0, 51)
    require(ffi.release(inc) == 0, 52)
    require(ffi.release(read_count) == 0, 53)
}

fn main() {
    require(ffi.open("unknown") < 0 && len(ffi.error()) > 0, 54)
    require(ffi.open("./missing.so") < 0, 55)
    require(ffi.open("libm.so.6\0") < 0, 56)
    let lib = ffi.open("libm.so.6")
    require(lib > 0, 57)
    require(ffi.bind(lib, "sin", "(i32)->i32") < 0, 58)
    require(ffi.bind(lib, "bogus", "()->i32") < 0, 59)
    let f = ffi.bind(lib, "sqrt", "(f64)->f64")
    require(ffi.arg_float(f, 1, -1.0) == 0, 60)
    bad_real(ffi.call_float(f))
    require(ffi.arg_float(f, 1, 9.0) == 0, 61)
    require(real(ffi.call_float(f)) == 3.0, 62)
    require(ffi.release(f) == 0, 63)
    require(ffi.close(lib) == 0 && ffi.close(lib) < 0, 64)
    let h = ffi.open("./测试 插件.so")
    require(h > 0 && h != lib, 65)
    require(ffi.bind(lib, "sqrt", "(f64)->f64") < 0, 66)
    require(ffi.bind(h, "unmarked", "()->i64") < 0, 67)
    require(ffi.bind(h, "identity", "(i32)->i32") < 0, 68)
    require(ffi.bind(h, "identity", "(i64,)->i64") < 0, 69)
    require(ffi.bind(h, "missing", "()->i64") < 0, 70)
    require(ffi.bind(h, "wrong_kind", "()->i64") < 0, 71)
    require(ffi.bind(h, "badptr", "()->str") < 0, 72)
    require(ffi.bind(h, "ticks", "()->i64\0") < 0, 73)
    verify_numbers(h)
    verify_text(h)
    verify_void(h)
    require(ffi.close(h) == 0, 74)
    println("ok")
}
KUN
limit "$kun" run --checked trial.kun >vm
grep -qx ok vm
limit "$kun" build trial.kun trial
limit ./trial >elf
cmp vm elf
printf '%s\n' 'PASS: std.ffi typed libm and external shared objects, mixed C ABI, UTF-8, exact integers, stale handles, fork guard, VM, native and canonical.'
