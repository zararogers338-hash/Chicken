#!/bin/sh
# Exercise the optimizer on real paths and their alternate (failure) paths.
set -eu
cd "$(dirname "$0")/.."
root=$PWD
kun="$root/bin/kun"
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
trap 'exit 1' INT TERM HUP
export KUN_NATIVE_BACKEND=register KUN_CACHE_DIR="$d/cache"
unset KUN_REFERENCE KUN_B29_STREAM KUN_B29_EQUIV KUN_B29_LINKED KUN_GC_BACKEND
cd "$d"
cat >branches.kun <<'KUN'
fn check(data: ints, top: int) {
    let i = 0
    let positive = 0
    let other = 0
    while i <= top {
        let x = data[i]
        if x < 0 { exit(17) }
        if x != 1 { positive = positive + 1 } else { other = other + 1 }
        if x == 2 { positive = positive + 9 }
        if x > 2 {
            if x < 10 { other = other + x } else { other = other - 1 }
        }
        i = 1 + i
    }
    println(positive)
    println(other)
}
fn many(a: ints, b: ints, c: ints, d: ints, e: ints, f: ints) {
    let i = 0
    while !(i >= len(a)) {
        let u = a[i]
        let v = b[i]
        let w = c[i]
        let y = d[i]
        let z = e[i]
        let p = u + v
        let q = w - z
        let t = y + u
        let r = p + q + t
        f[i] = r
        b[i] = a[i] + f[i]
        i = i + 1
    }
    println(f[5])
    println(b[5])
}
fn main() {
    let x = array(int, 9)
    let y = array(int, 9)
    let mode = read()
    x[0] = 1
    x[1] = 2
    x[2] = 3
    x[3] = 11
    if mode == 66u { x[7] = -1 }
    print("start ")
    check(x,8)
    many(x,y,x,y,x,x)
    many(x,x,y,x,y,y)
    many(x,y,x,y,x,y)
    if mode == 67u { check(x,9) }
    if mode == 68u { check(x,int(9223372036854775807u)) }
    if mode == 69u { check(x,-1) }
    println("done")
}
KUN
cat >walk.kun <<'KUN'
fn scan(a: ints,b: ints,i: int,j: int,high: int,last: int) {
    let count = 0
    let sum = 0
    while i < high && j < last {
        let left = a[i]
        let right = b[j]
        if left < right {
            i = i + 1
        } else {
            if left > right {
                j = j + 1
            } else {
                sum = sum + left
                count = count + 1
                i = i + 1
                j = j + 1
            }
        }
    }
    println(i)
    println(j)
    println(count)
    println(sum)
}
fn main() {
    let mode = read()
    let a = array(int, 221)
    let b = array(int, 117)
    let i = 0
    while i < len(a) { a[i] = 2*i - 100; i = i+1 }
    i = 0
    while i < len(b) { b[i] = 3*i - 45; i = i+1 }
    scan(a,b,0,1,221,117)
    scan(b,a,11,2,117,221)
    scan(a,a,1,0,213,213)
    scan(b,b,11,117,108,115)
    if mode == 66u { scan(a,b,-1,1,1,2) }
    if mode == 67u { scan(a,b,0,0,222,118) }
    if mode == 68u {
        a[0] = int(9223372036854775807u)
        a[1] = a[0]
        scan(a,a,0,0,2,2)
    }
    println("done")
}
KUN
for base in branches walk;do
    "$kun" build --b29 --opt-stats "$base.kun" "$base" 2>"$base.log" || { cat "$base.log" >&2;exit 1; }
    grep -Eq 'branch_sites=[1-9]' "$base.log" || { cat "$base.log" >&2;exit 1; }
    if [ "$base" = walk ];then
        grep -Eq 'cursor_loops=[1-9]' walk.log
    else
        grep -Eq 'spilled_locals=[1-9].*multi_arrays=[1-9]' branches.log
        grep -Eq 'equiv_loops=[1-9]' branches.log
    fi
    "$kun" bytecode -O "$base.kun" "$base.cvm"
    for input in A B C D E;do
        r=0; v=0
        printf %s "$input" | timeout 5 "$root/seed/egg-system" "$base.cvm" >ref 2>referr || r=$?
        printf %s "$input" | timeout 5 "./$base" >got 2>goterr || v=$?
        test "$r" -eq "$v" && test "$r" -ne 124 || exit 1
        cmp ref got
        cmp referr goterr
        case "$base/$input" in
          branches/B) test "$r" = 17 ;;
          */A|*/E) test "$r" = 0;grep -qx done got ;;
          *) test "$r" = 70 ;;
        esac
    done
done
echo 'PASS: equivalent guards, real early exits, if/else, six arrays, register spills, two cursors, bounds, aliases and overflow.'
