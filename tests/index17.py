"""Run with python3 -B tests/index17.py from a release or working directory."""
from pathlib import Path
import tempfile
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from kun_index import API, LIB, complete, definition, hover, symbols


def request(fn, code, docs=None, path=None):
    before, after = code.split("|")
    character = len(before.rsplit("\n", 1)[-1].encode("utf-16-le")) // 2
    return fn(before + after, str(path or ENTRY), before.count("\n"), character, docs or {})


def names(code, docs=None, path=None):
    return {i["label"]: i for i in request(complete, code, docs, path)}


def signature(code):
    return request(hover, code)["contents"]["value"]


def test_position():
    code = 'fn main() {\r\n    print("🐔🐣"); pri|nt\r\n}'
    c = names(code)
    assert set(c) == {"print", "println"}
    assert c["println"]["textEdit"] == {
        "range": {"start": {"line": 1, "character": 19},
                  "end": {"line": 1, "character": 24}},
        "newText": "println",
    }
    for suffix in ('"pri|', '"pri|"', '"a\\"pri|"', "// pri|", "# pri|",
                   "/* abc\npri| */", "/* pri|", '"""pri|'):
        code = "fn main() { " + suffix
        assert not names(code), code
        assert request(hover, code) is None
    code = 'fn main() { /*🐣*/ let value = 42\n println(val|ue) }'
    assert request(definition, code)["range"]["start"] == {"line": 0, "character": 23}
    assert "let value: int" in signature(code)


def test_scope():
    code = '''fn other() { let hidden = 7 }
fn alpha(key: string, count: int) {
    let start = 3
    |
    let later = 10
}
fn end(v: int) -> int { return v }
'''
    c = names(code)
    assert {"if", "match", "println", "key", "count", "start", "end"} <= c.keys()
    assert not {"later", "hidden", "v"} & c.keys()
    assert c["end"]["detail"] == "fn end(v: int) -> int"
    assert request(definition, code.replace("|", "en|d(start)"))["range"]["start"]["line"] == 6
    assert {"int", "string", "List", "Result"} <= names("import std.string\nfn main(){ let n: |").keys()
    assert "print" not in names("fn f() -> |")
    assert "T" in names("fn head<T>(seq: List<T>) -> T { let item: |")
    assert not names("fn main(){ no_such_name.| }")
    assert "push" in names("fn f(seq: List<int>) { seq.p| }")
    assert "value: bool" in signature("fn f(){ let xs = List<bool>()\nxs.pus|h(true) }")
    assert "Option<float>" in signature("fn f(){ let xs: Map<string,float>=Map<string,float>()\n"
                                         "let alias = xs\nalias.tr|y_get(\"x\") }")
    s = '''struct Pair<A, B> { first: A, second: B }
fn pair<A,B>(x: A, y: B) -> Pair<A, B> { return new Pair<A, B>(x, y) }
fn main() { let p = pair<int, string>(42, "游隼"); println(p.|) }'''
    c = names(s)
    assert set(c) == {"first", "second"} and c["second"]["detail"] == "second: string"
    assert request(definition, s.replace(".|", ".fi|rst"))["range"]["start"]["line"] == 0


def test_match():
    assert set(names("fn f(){ let v = Option<int>.|")) == {"Some", "None"}
    s = """enum Reading { Seen(int), Missing }
fn record(value: Reading) {
    let count = false
    match value {
        Seen(count) => { println(in_arm) }
        Missing => println(in_other)
    }
    println(outside)
}"""
    assert "count: int" in signature(s.replace("in_arm", "cou|nt"))
    assert "count: bool" in signature(s.replace("in_other", "cou|nt"))
    assert "count: bool" in signature(s.replace("outside", "cou|nt"))
    assert set(names(s.replace("Seen(count)", "|"))) == {"Seen", "Missing"}
    assert set(names(s.replace("Seen(count)", "Reading.|"))) == {"Seen", "Missing"}
    assert "print" in names(s.replace("println(in_arm)", "pri|"))
    assert "push" in names("fn f(x: Option<List<int>>){ match x { Some(xs) => { xs.| } None => {} } }")
    assert "has" in names("fn f(x: Result<Map<string,int>,string>){ match x { Ok(m) => m.| } }")
    assert "problem" not in names("fn f(x: Result<int,string>){ match x { Err(problem) => "
                                  "println(problem)\n Ok(n) => println(|) } }")
    assert "problem" in names("fn f(x: Result<int,string>){ match x { Err(problem) => "
                              "do_it(1, |)\n Ok(n) => println(n) } }")
    outline = symbols(s, str(ENTRY))
    assert [item["name"] for item in outline] == ["Reading", "record"]
    assert [item["name"] for item in outline[0]["children"]] == ["Seen", "Missing"]


def test_libraries():
    modules = {"math", "string", "collections", "csv", "random", "os", "fs", "net",
               "task", "json", "http", "regex", "datetime", "db", "dataset", "num", "table", "bits", "buffer"}
    modules.update(k for k in ("async", "ffi") if (LIB / (k + ".kun")).is_file())
    assert set(names("import std.|")) == modules
    assert set(names("import chicken.|")) == {"ml"}
    assert not names('fn main(){ print("import std.csv"); csv.| }')
    for k, api in API.items():
        prefix = "chicken" if k == "ml" else "std"
        c = names(f"import {prefix}.{k}\nfn main() {{ {k}.| }}")
        assert set(c) == set(api.split()), k
    assert "sqrt" in names("import std.random\nfn main() { math.| }")
    assert "Result<int, string>" in signature("import std.string\nfn main(){ string.try_|int() }")
    s = "import std.csv\nfn main(){ match csv.try_read(\"file\") { Ok(t) => { t.| } } }"
    assert set(names(s)) == {"rows", "cols", "data"}
    loc = request(definition, "import std.csv\nfn main(){ csv.try_re|ad() }")
    assert loc["uri"].endswith("/stdlib/kun/csv-result.kun")
    assert loc["range"]["start"]["line"] == 7


def test_abstractions():
    code = """interface Animal { fn speak(self) -> string }
struct Chicken { eggs: int }
impl Chicken {
    fn hatch() -> Chicken { return new Chicken(0) }
    fn lay(self) { self.eggs = self.eggs + 1 }
}
impl Animal for Chicken {
    fn speak(self) -> string { return "咯咯咯" }
}
fn voice<T: Animal>(x: T) -> string { return x.speak() }
fn hello(x: Animal) -> string { return x.speak() }
fn main() {
    let c = Chicken.hatch()
    c.lay()
    println(c.speak())
}
"""
    c = names(code.replace("c.lay()", "c.|"))
    assert set(c) == {"eggs", "lay", "speak"}
    assert c["lay"]["kind"] == 2 and "self: Chicken" in c["lay"]["detail"]
    assert set(names(code.replace("Chicken.hatch()", "Chicken.|"))) == {"hatch"}
    assert "speak" in names(code.replace("c.lay()", "Chicken.hatch().|"))
    assert "eggs" in names(code.replace("self.eggs =", "self.| ="))
    assert set(names(code.replace("return x.speak()", "return x.|", 1))) == {"speak"}
    assert request(definition, code.replace("c.speak()", "c.spe|ak()"))["range"]["start"]["line"] == 7
    assert request(definition, code.replace("x.speak()", "x.s|peak()", 1))["range"]["start"]["line"] == 0
    assert "T: Animal" in signature(code.replace("fn voice", "fn vo|ice"))
    assert "Animal" in names(code.replace("x: Animal", "x: |"))
    assert "lay" not in names(code.replace("c.lay()", "|"))
    outline = symbols(code,str(ENTRY))
    assert "impl Animal for Chicken" in [o["name"] for o in outline]
    assert [o["name"] for o in outline[2]["children"]] == ["hatch","lay"]
    assert "await" not in names("fn main() { | }") or "async" in API
    assert {"impl","interface","for","in"} <= set(names("|"))
    assert "Fn" in names("fn f(x: |")
    assert "key: int" in signature("fn main() { for ke|y in 0..4 { println(key) } }")
    assert "key: int" in signature("fn main() { for key in 0..4 { println(ke|y) } }")
    assert "n: string" in signature('fn f(){ let words = ["hi"]; for n in words { println(n|) } }')
    assert "n" not in names('fn f(){ for n in ["hi"] { println(n) } | }')
    assert "Fn<int, int>" in signature("fn add(n:int)->Fn<int,int>{return x=>x+n} fn f(){let z = add(1); z|(2)}")
    assert "x: int" in signature("fn f(){ let g: Fn<int,int> = x => x| + 1 }")
    assert "x: int" in signature("fn f(){ let g = (x: int) => x| + 1 }")
    assert "x" not in names("fn f(){ let xs = [1,2]; xs.map(x => x + 1); | }")
    assert "x: int" in signature("fn f(){let xs = [1,2]; xs.filter(x => x| >= 0) }")
    assert {"filter", "map"} <= set(names("fn f(){let xs = [1,2]; xs.filter(x => x >= 0).| }"))
    assert "i: int" in signature("fn f(){let xs = [1,2]; for i in xs.map(x=>x+1){ println(i|) }}")
    s = 'import std.string\nfn f(s:string)->Result<int,string>{let n=string.try_int(s)?; return Ok(n|)}'
    assert "n: int" in signature(s)
    assert "?" in names(s.replace("n|", "n").replace(")?;", ")|;"))
    assert "提前返回" in signature(s.replace("n|", "n").replace(")?;", ")?|;"))
    assert "z: int" in signature("fn id<T>(x:T)->T{return x} fn f(){let z=id(42); println(z|)}")


def test_system_modules():
    if "async" in API:
        assert {"async", "spawn", "await", "yield"} <= set(names("fn f(){ | }"))
        code = """import std.async
async fn worker() -> int { yield; return 2 }
async fn main() {
    let token = spawn worker()
    let answer = await token
    println(ans|wer)
}"""
        assert "answer: int" in signature(code)
        assert "async fn worker" in signature(code.replace("ans|wer", "answer").replace("spawn worker","spawn wor|ker"))
        assert "timeout_ms" in signature("import std.async\nasync fn f(){ await async.read|able(3, 80) }")
        loc = request(definition, "import std.async\nasync fn f(){ await async.read|able(3, 80) }")
        assert loc["uri"].endswith("/stdlib/kun/async.kun")
        assert "monotonic_ms" in names("import std.async\nfn main(){ os.| }")
    if "ffi" in API:
        assert "Result<float, string>" in signature("import std.ffi\nfn main(){ffi.call_floa|t(1)}")
        loc = request(definition, "import std.ffi\nfn f(){ ffi.bi|nd(1, x, y) }")
        assert loc["uri"].endswith("/stdlib/kun/ffi.kun")


def test_modules():
    lib = ENTRY.parent / "tools" / "ops.kun"
    lib.parent.mkdir()
    lib.write_text("pub fn old() {}\nfn hidden() {}")
    code = "import local.tools.ops as calc\nfn main() { calc.| }"
    assert set(names(code)) == {"old"}
    docs = {str(lib): "fn hidden() {}\nexport fn fresh(x: int) -> int { return x }"}
    assert set(names(code, docs)) == {"fresh"}
    assert set(names("import local.tools.|", docs)) == {"ops"}
    assert request(definition, code.replace("calc.|", "calc.fre|sh"), docs)["uri"] == lib.as_uri()
    assert request(definition, code.replace("ops", "op|s").replace("calc.|", "calc."), docs)["uri"] == lib.as_uri()
    app = ENTRY.parent / "app"
    test = app / "tests" / "smoke.kun"
    dep = app / ".egg" / "deps" / "my-math" / "src" / "lib.kun"
    manifest = app / "Egg.toml"
    docs = {str(dep): "pub fn double(n: int) -> int { return 2*n }",
            str(app / "src" / "helper.kun"): "pub fn util() {}",
            str(manifest): '[dependencies]\nmy-math = "1.0.0"\n'}
    assert "util" in names("import local.helper\nfn f(){ helper.| }", docs, test)
    assert "double" in names("import my_math\nfn f(){ my_math.| }", docs, test)
    docs.pop(str(manifest))
    docs[str(app / "Eggfile")] = 'app "example" { /* use "my-math" */ }'
    assert not names("import my_math\nfn f(){ my_math.| }", docs, test)
    docs[str(app / "Eggfile")] = 'app "example" { use "my-math" }'
    assert "double" in names("import my_math\nfn f(){ my_math.| }", docs, test)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="kun-index-") as temp:
        ENTRY = Path(temp) / "main.kun"
        test_position()
        test_scope()
        test_match()
        test_libraries()
        test_abstractions()
        test_system_modules()
        test_modules()
    print("PASS: Kun completion, hover, UTF-16 edits, scoping, outlines and source navigation.")

