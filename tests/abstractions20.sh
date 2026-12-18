#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
printf '%s\n' '小黑子 产蛋数 3' 咯咯咯 嘎嘎嘎 嘎嘎嘎 94 99 >"$tmp/expected"
bin/kun run --checked examples/abstractions.kun >"$tmp/vm"
bin/kun expand examples/abstractions.kun >"$tmp/lower.kun"
bin/kun run "$tmp/lower.kun" >"$tmp/lower"
bin/kun format examples/abstractions.kun >"$tmp/canonical.chh4"
bin/chicken run "$tmp/canonical.chh4" >"$tmp/glyph"
bin/kun build examples/abstractions.kun "$tmp/app"
"$tmp/app" >"$tmp/native"
for file in vm lower glyph native; do cmp "$tmp/expected" "$tmp/$file";done
echo 'PASS: methods, constructors, interface dispatch, constrained calls and returned closures agree in VM, ELF, expanded and canonical Kun.'

cat >"$tmp/types.kun" <<'KUN'
interface Shape {
    fn area(self) -> int
}
struct Square { side: int }
struct Line { width: int }
impl Shape for Square { fn area(self)->int { return self.side * self.side } }
impl Shape for Line { fn area(self)->int { return 0 } }
fn choose(real: bool) -> Shape {
    if real { return new Square(6) }
    return new Line(6)
}
fn area_of<T: Shape>(x: T)->int { return x.area() }
fn id<T>(v:T) -> T { return v }
fn first<T>(items:List<T>) -> Option<T> { return items.try_get(0) }
fn main(){
    let shape:Shape = choose(true)
    kfc()
    println(shape.area())
    shape = choose(false)
    println(shape.area())
    println(area_of(new Square(3)))
    println(area_of<Line>(new Line(1)))
    println(id("小鸡"))
    println(id(42))
    let xs = [17, 29]
    match first(xs) {
        Some(n) => println(n)
        None => exit(70)
    }
}
KUN
printf '%s\n' 36 0 9 0 小鸡 42 17 > "$tmp/types"
bin/kun run "$tmp/types.kun" >"$tmp/actual"
cmp "$tmp/types" "$tmp/actual"
echo 'PASS: dynamic interface values, method calls after KFC, constrained specializations and inferred generic list arguments.'

cat >"$tmp/propagate.kun" <<'KUN'
import std.json
fn a() -> int { print("A"); return 7 }
fn b(ok: bool) -> Result<int,string> {
    print("B")
    if ok { return Ok(2) }
    return Err("!")
}
fn plus(x:int, y:int) -> int { print("C"); return x + y }
fn checked(ok: bool) -> Result<int,string> {
    return Ok(plus(a(), b(ok)?))
}
fn display(ok: bool) {
    match checked(ok) {
        Ok(n) => println(n)
        Err(reason) => println(reason)
    }
}
fn count(source: string) -> Result<int,string> {
    let d = json.parse(source)?
    return d.int(d.get(0, "count"))
}
fn plus_one(xs:List<int>) -> Option<int> {
    let value = xs.try_get(0)?
    return Some(value+1)
}
fn main() {
    display(false)
    display(true)
    match count("{\"count\":3}") {
        Ok(n) => println(n)
        Err(_) => exit(72)
    }
    let empty = List<int>()
    match plus_one(empty) {
        Some(_) => exit(73)
        None => println("none")
    }
    empty.push(0)
    match plus_one(empty) {
        Some(v) => println(v)
        None => exit(74)
    }
}
KUN
printf '%s\n' 'AB!' 'ABC9' 3 none 1 >"$tmp/ordered"
bin/kun run --checked "$tmp/propagate.kun" >"$tmp/actual"
cmp "$tmp/ordered" "$tmp/actual"
echo 'PASS: Option/Result propagation preserves left-to-right evaluation and exactly-once side effects.'
reject(){
    printf '%s\n' "$1" >"$tmp/bad.kun"
    rc=0
    bin/kun check "$tmp/bad.kun" >"$tmp/out" 2>"$tmp/err" || rc=$?
    if [ "$rc" != 65 ] || [ -s "$tmp/out" ] || ! grep -Fq "$2" "$tmp/err";then
        cat "$tmp/bad.kun" "$tmp/err" >&2;exit 1
    fi
}
reject 'struct C { n:int } impl C { fn f(self){} fn f(self){} } fn main(){}' E0901
reject 'interface A {fn foo(self) -> int} struct C{n:int} impl A for C {fn foo(self) -> string {return "no"}} fn main(){}' E0902
reject 'interface A {fn f(self)->int} struct C{n:int} impl A for C{fn f(self)->int{return 1}} fn get<T:A>(x:T)->int{return x.f()} fn main(){println(get(42))}' E0903
reject 'fn ok() -> Result<int,string> {return Ok(1)} fn main(){let a=ok()?}' E0906
reject 'fn f() -> Result<int,string> {return Ok(2)} fn bad()->Option<int>{let a=f()?;return Some(a)} fn main(){}' E0906
echo 'PASS: incomplete interfaces, bad constraints, duplicate methods and invalid propagation are diagnosed.'

