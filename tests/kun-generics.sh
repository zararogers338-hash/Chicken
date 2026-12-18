#!/bin/sh
# Ensure specialization substitutes through declarations, nested uses, and KFC.
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
trap 'exit 1' INT TERM HUP
cat >"$tmp/test.kun" <<'KUN'
struct Box<T> { value: T }
struct Pair<A, B> { left: A, right: B }

fn main() {
    let numbers = make<int>(7)
    let words = make<string>("燕")
    let point = new Pair<int, string>(numbers.get(0), words.pop())
    let wrapper = new Box<Pair<int, string>>(point)
    kfc()
    println(wrapper.value.left)
    println(wrapper.value.right)
    match first<int>(numbers) { None => exit(91), Some(v) => println(v) }
    match first<string>(words) { None => println("empty"), Some(_) => exit(92) }
    let small:List<int>=List<int>()
    small.push(4)
    println(twice<int>(small.get(0)))
    println(twice<float>(0.75))
    println(power<int>(2, 5))
    let maybe: Option<List<int>> = Some(numbers)
    match maybe { Some(v) => println(v.get(0)), None => exit(94) }
    let scores = Map<string, int>()
    scores.put("a", 42)
    let ok: Result<Map<string,int>, string> = Ok(scores)
    match ok { Ok(v) => println(v.get("a", 0)), Err(_) => exit(95) }
    let cats: Option<ch> = Some(hen())
    kfc()
    match cats { Some(h) => println(alive(h)), None => exit(93) }
}

fn twice<T>(x: T) -> T { return x + x }
fn make<T>(x: T) -> List<T> {
    let a = List<T>()
    a.push(x)
    return a
}
fn first<T>(xs: List<T>) -> Option<T> { return xs.try_get(0) }
fn power<T>(x: T, n: int) -> T {
    if n < 2 { return x }
    return x * power<T>(x, n - 1)
}
KUN
printf '%s\n' 7 燕 7 empty 8 1.5 32 7 42 true >"$tmp/gold"
bin/kun run "$tmp/test.kun" >"$tmp/out"
cmp "$tmp/out" "$tmp/gold"
bin/kun build --checked "$tmp/test.kun" "$tmp/test"
"$tmp/test" >"$tmp/out"
cmp "$tmp/out" "$tmp/gold"
bin/kun format "$tmp/test.kun" >"$tmp/test.chh4"
bin/chicken run "$tmp/test.chh4" >"$tmp/out"
cmp "$tmp/out" "$tmp/gold"
reject(){
    printf '%s\n' "$1" >"$tmp/fail.kun"
    status=0
    bin/kun check "$tmp/fail.kun" >"$tmp/out" 2>"$tmp/err" || status=$?
    [ "$status" = 65 ] && [ ! -s "$tmp/out" ] && grep -Fq "$2" "$tmp/err" ||
        { cat "$tmp/err" >&2; echo "wrong error; expected $2" >&2; exit 1; }
}
reject 'fn id<T>(x:T) -> T { return x } fn main() { println(id<int>("a")) }' E0503
reject 'fn id<T,T>(x:T) -> T { return x } fn main(){}' E0814
reject 'fn f<T>(x:T) -> T { return x } fn main(){println(f<int,float>(3))}' E0601
reject 'struct Box<T> { v: T } fn main(){ let x = new Box<float>(1) }' E0503
reject 'fn main(){let x = List<float>(); x.remove(3)}' E0817
reject 'fn main(){let v: Result<int,string> = Ok(true)}' E0503
reject 'fn main(){let a = new Option<int>(1,2,3)}' E0823
reject 'fn main(){let __gfield = 3}' E0810
reject 'pub fn foo<T>(x:T) -> T { return x }' E0815
reject 'pub fn foo(x:Option<int>) -> int {return 1}' E0815
# Generic code inside a public function does not change its concrete ABI.
cat >"$tmp/helper.kun" <<'KUN'
pub fn f(x: int) -> int {
    let items = List<int>()
    items.push(x)
    match items.try_get(0) { Some(n) => return n, None => return -1 }
}
KUN
printf 'import helper\nfn main() { println(helper.f(42)) }\n' >"$tmp/client.kun"
[ "$(bin/kun run "$tmp/client.kun")" = 42 ]
printf '%s\n' 'PASS: generic functions and records, recursive and nested specialization, diagnostics and typed external ABI.'
