"""Read-only, error-tolerant Kun source index used by the language server.

Coordinates inside a Unit are code point offsets or token indexes. Only ranges
leaving this module are converted to UTF-16. No code from projects is executed.
"""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field, replace
from functools import lru_cache
from itertools import islice
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / "stdlib" / "kun"
MAX_SOURCE = 131072

# Bundle entry points, excluding private implementation helpers. Signatures and
# source positions come from the actual shipped .kun files.
API = {
    "bits": "band bor bxor bnot shl shr rol ror popcount clz ctz",
    "buffer": "make len get set fill pack copy write",
    "num": "zeros ones full arange eye from_floats copy_to get set rows cols size copy reshape transpose "
           "add sub mul div scale affine dot sum mean min max matmul solve hstack close "
           "error simd lanes threads cores workers memory",
    "table": "read_csv parse_csv rows columns name value cell column filter_ge where sum mean min max "
             "group_sum group_count group_mean close error",
    "dataset": "open open_array open_csv next count close columns error int text raw cell sum_int sum_column",
    "json": "parse valid get at key size kind text int float raw stringify quote array object select_int select_text select_raw",
    "http": "get post read_request reply header",
    "datetime": "now_ms is_leap days_in_month parse format utc weekday",
    "regex": "check find is_match fullmatch count capture replace replace_all error",
    "db": "open close exec prepare bind_int bind_text bind_float bind_blob bind_null step reset "
          "finalize column_count column_type column_name column_int column_float column_text "
          "column_blob is_null changes last_id begin commit rollback error",
    "os": "pid argc arg env cwd unix_ms monotonic_ms sleep_ms",
    "fs": "read_text write_text append_text exists is_dir size mkdir remove rmdir rename",
    "net": "listen connect port accept send recv recv_exact close timeout shutdown_write",
    "task": "fork join try_join pair send recv close",
    "math": "pi e abs min max floor ceil round sqrt exp log log2 log10 powi pow "
            "sin cos tan hypot atan2 atan sigmoid tanh",
    "random": "new next float int shuffle normal",
    "string": "valid len slice trim find contains split join concat replace "
              "int from_int float try_int try_float",
    "collections": "list queue at update array push unshift pop shift sort map put "
                   "get has remove keys set add contains discard count",
    "csv": "parse read get write try_read try_parse",
    "ml": "zeros matmul mse net predict gradient fit save load",
}
# A single source index ships with staged releases. Only advertise installed
# libraries. The scheduler lowers suspension points before ordinary calls.
SUSPEND = {"sleep_ms": "sleep_ms(ms: int)",
           "readable": "readable(fd: int, timeout_ms: int) -> int",
           "writable": "writable(fd: int, timeout_ms: int) -> int"}
if (LIB / "async.kun").is_file():
    API["async"] = "now " + " ".join(SUSPEND)
if (LIB / "ffi.kun").is_file():
    API["ffi"] = "open close bind arg_int arg_float arg_text call_int call_float call_void reset release error"
BUNDLED = {("chicken" if n == "ml" else "std", n) for n in API}
TYPES = "int uint float bool byte string ch ints uints floats bools bytes strs chs".split()
KEYWORDS = "import as pub export fn struct enum let return if else while match new impl interface for in".split()
if "async" in API:
    KEYWORDS += ["async", "await", "spawn", "yield"]
BUILTINS = """
print(value)
println(value)
text(value)
putc(value)
exit(status: int)
array(type, length: int)
len(value) -> int
resize(array, length: int)
freeze(buffer: bytes, length: int) -> string
read() -> uint
hen() -> ch
cock() -> ch
basket() -> ch
hatch(mother: ch, father: ch, rule: ch) -> ch
grow(who: ch, role: int) -> bool
role(who: ch) -> int
alive(who: ch) -> bool
trait(who: ch, key: int) -> int
has(who: ch, key: int) -> bool
teach(who: ch, key: int, value: int) -> bool
link(owner: ch, slot: int, weak: bool, who: ch) -> bool
edge(owner: ch, slot: int) -> ch
live() -> int
fault() -> int
conf() -> int
freed() -> int
open(path: string) -> uint
create(path: string) -> uint
getb(fd: uint) -> uint
send(fd: uint, value: byte) -> uint
close(fd: uint) -> uint
readn(fd: uint, buffer: bytes) -> uint
writen(fd: uint, buffer: bytes, length: uint) -> uint
kfc()
gcstep(budget: int)
blocks() -> int
cells() -> int
arena() -> int
peak() -> int
swept() -> int
cycles() -> int
autos() -> int
"""
METHODS = {
    "List": ["len() -> int", "get(i: int) -> T", "try_get(i: int) -> Option<T>",
             "set(i: int, value: T)", "push(value: T)", "pop() -> T", "map(f: Fn<T, U>) -> List<U>",
             "filter(f: Fn<T, bool>) -> List<T>"],
    "Map": ["len() -> int", "get(key: string, fallback: T) -> T",
            "try_get(key: string) -> Option<T>", "put(key: string, value: T)",
            "has(key: string) -> bool", "remove(key: string) -> bool"],
}

_CK = dict(method=2, fn=3, field=5, var=6, module=9, enum=13, keyword=14,
           literal=12, variant=20, struct=22, interface=25, type=25)
_SK = dict(module=2, field=8, enum=10, fn=12, var=13, variant=22, struct=23, type=26, method=6, interface=11, impl=3)
ID = re.compile(r"[a-zA-Z_][a-zA-Z_0-9]*")
# Each alternative consumes input, including unterminated strings and comments.
TOKEN = re.compile(
    r'(?P<comment>(?://|#)[^\n]*|/\*[\s\S]*?(?:\*/|\Z))'
    r'|(?P<string>"(?:\\[^\n]|[^"\\\n])*(?:"|\\?(?=\n|\Z)))'
    r'|[A-Za-z_][A-Za-z_0-9]*|\d+(?:\.\d+|[iu])?|->|=>|==|!=|&&|\|\||\.\.|\S'
)


def split_type(value):
    """Split only outer arguments, e.g. Result<Map<string, int>, string>."""
    base, opening, inside = value.partition("<")
    args = []
    if opening:
        depth = start = 0
        for i, c in enumerate(inside):
            if depth == 0 and c in ",>":
                args.append(inside[start:i].strip())
                start = i + 1
            depth += (c == "<") - (c == ">")
    return base, args


def substitute(text, params, args):
    mapping = dict(zip(params, args))
    return ID.sub(lambda m: mapping.get(m[0], m[0]), text) if mapping else text


@dataclass
class Symbol:
    name: str
    kind: str
    detail: str
    typ: str = ""
    location: dict = None
    span: dict = None
    public: bool = False
    params: tuple = ()
    members: dict = field(default_factory=dict)
    body: tuple = (0, 0)
    constraints: dict = field(default_factory=dict)
    receiver: bool = False
    awaited: str = ""

    def outline(self):
        result = dict(name=self.name, kind=_SK[self.kind], detail=self.detail,
                      range=self.span or self.location["range"],
                      selectionRange=self.location["range"])
        if self.members and self.kind not in ("fn", "method"):
            result["children"] = [child.outline() for child in self.members.values()]
        return result


def callable_symbol(signature, kind="fn"):
    name = signature.split("(")[0]
    return Symbol(name, kind, "fn " + signature, signature.partition(" -> ")[2])


def catalog():
    result = {k: Symbol(k, "keyword", k) for k in KEYWORDS}
    for name in TYPES + ["List", "Map", "Option", "Result", "Fn"]:
        result[name] = Symbol(name, "type", name, name)
    for name, typ in [("true", "bool"), ("false", "bool"), ("none", "ch")]:
        result[name] = Symbol(name, "literal", name + ": " + typ, typ)
    for name, detail in [("Some", "Option<T>.Some(T)"), ("None", "Option<T>.None"),
                         ("Ok", "Result<T, E>.Ok(T)"), ("Err", "Result<T, E>.Err(E)")]:
        result[name] = Symbol(name, "variant", detail)
    for entry in BUILTINS.strip().splitlines():
        s = callable_symbol(entry)
        result[s.name] = s
    for method, arg, ret in (("bits", "x: float", "uint"), ("from_bits", "bits: uint", "float")):
        result["float"].members[method] = Symbol(
            method, "method", f"fn float.{method}({arg}) -> {ret}", ret)
    return result


CATALOG = catalog()


class Unit:
    def __init__(self, text, path):
        self.text = text
        self.path = Path(path).absolute()
        self.uri = self.path.as_uri()
        self.lines = [0] + [m.end() for m in re.finditer("\n", text)]
        self.wide = [i for i, c in enumerate(text) if ord(c) > 0xFFFF]
        self.tokens, self.mates, self.excluded, self.parents = [], {}, [], []
        stack = []
        for m in TOKEN.finditer(text):
            word = m[0]
            if m.lastgroup:
                closed = (word.startswith("/*") and word.endswith("*/") and len(word) >= 4
                          or word.startswith('"') and len(word) > 1 and word.endswith('"')
                          and (len(word[:-1]) - len(word[:-1].rstrip("\\"))) % 2 == 0)
                self.excluded.append((m.start(), m.end(), closed))
                if m.lastgroup == "comment":
                    continue
            i = len(self.tokens)
            self.parents.append(stack[-1][1] if stack else -1)
            if word in ("(", "{", "["):
                stack.append((word, i))
            elif stack and {"(": ")", "{": "}", "[": "]"}[stack[-1][0]] == word:
                _, j = stack.pop()
                self.mates[j] = i
                self.mates[i] = j
            self.tokens.append(m)
        self.parents.append(stack[-1][1] if stack else -1)
        self.n = len(self.tokens)
        self.decls = {}
        self.impls = []
        self.methods = {}
        self.functions = []
        self.definitions = {}
        self.imports = {}
        self.parse()

    def at(self, i):
        return self.tokens[i][0] if 0 <= i < self.n else ""

    def start(self, i):
        return self.tokens[i].start() if 0 <= i < self.n else len(self.text)

    def end(self, i):
        return self.tokens[i].end() if 0 <= i < self.n else len(self.text)

    def position(self, offset):
        line = bisect_right(self.lines, offset) - 1
        start = self.lines[line]
        width = bisect_left(self.wide, offset) - bisect_left(self.wide, start)
        return {"line": line, "character": offset - start + width}

    def offset(self, line, character):
        if not 0 <= line < len(self.lines):
            return len(self.text)
        start = self.lines[line]
        end = self.lines[line + 1] - 1 if line + 1 < len(self.lines) else len(self.text)
        pos = start + max(0, character)
        for i in range(bisect_left(self.wide, start), len(self.wide)):
            if self.wide[i] >= pos:
                break
            pos -= 1
        return min(end, pos)

    def span(self, lo, hi):
        return {"start": self.position(lo), "end": self.position(hi)}

    def symbol(self, i, kind, detail, typ="", **kw):
        loc = dict(uri=self.uri, range=self.span(self.start(i), self.end(i)))
        item = Symbol(self.at(i), kind, detail, typ, loc, **kw)
        self.definitions[i] = item
        return item

    def type_at(self, i):
        if not ID.fullmatch(self.at(i)):
            return "", i
        if self.at(i + 1) != "<":
            return self.at(i), i + 1
        depth = 0
        for j in range(i + 1, min(i + 128, self.n)):
            name = self.at(j)
            if name not in ("<", ">", ",") and not ID.fullmatch(name):
                break
            depth += (name == "<") - (name == ">")
            if depth == 0:
                return "".join(self.at(k) for k in range(i, j + 1)).replace(",", ", "), j + 1
        return self.at(i), i + 1

    def bindings(self, lo, hi, kind, enum_name="", owner=""):
        result = {}
        start = lo
        while lo < hi:
            i, name = lo, self.at(lo)
            lo += 1
            if not ID.fullmatch(name):
                continue
            if kind == "variant":
                typ = ""
                if self.at(lo) == "(":
                    typ, lo = self.type_at(lo + 1)
                detail = enum_name + "." + name + (f"({typ})" if typ else "")
            elif owner and i == start and name == "self" and self.at(lo) != ":":
                typ, detail = owner, "self: " + owner
            elif self.at(lo) == ":":
                typ, lo = self.type_at(lo + 1)
                detail = name + ": " + typ
            else:
                continue
            result[name] = self.symbol(i, kind, detail, typ)
        return result

    def fn_header(self, i, owner=""):
        """Function headers, including interface declarations with no body."""
        start = i
        if self.at(start - 1) == "async":
            start -= 1
        public = self.at(start-1) in ("pub", "export")
        start -= int(public)
        j = i + 2
        params, bounds, labels = [], {}, []
        if self.at(j) == "<":
            j += 1
            while j < self.n and ID.fullmatch(self.at(j)):
                key = self.at(j)
                params.append(key)
                label = key
                j += 1
                if self.at(j) == ":" and ID.fullmatch(self.at(j+1)):
                    bounds[key], j = self.type_at(j+1)
                    label += ": " + bounds[key]
                labels.append(label)
                if self.at(j) != ",":
                    break
                j += 1
            j += int(self.at(j) == ">")
        detail = ("pub " if public else "") + ("async " if self.at(i-1) == "async" else "")
        detail += "fn " + ((owner + ".") if owner else "") + self.at(i+1)
        if labels:
            detail += "<" + ", ".join(labels) + ">"
        s = self.symbol(i+1, "method" if owner else "fn", detail, params=tuple(params),
                        constraints=bounds, public=public)
        if self.at(j) == "(":
            end = self.mates.get(j, self.n)
            s.members = self.bindings(j+1, end, "var", owner=owner)
            s.receiver = bool(owner) and self.at(j+1) == "self"
            s.detail += "(" + ", ".join(v.detail for v in s.members.values()) + ")"
            j = end + 1
            if self.at(j) == "->":
                s.typ, j = self.type_at(j+1)
                s.detail += " -> " + s.typ
        if self.at(j) == "{":
            end = self.mates.get(j, self.n)
            s.body = (j, end)
            j = end + 1
        s.span = self.span(self.start(start), self.end(j-1))
        self.functions.append(s)
        return s, j

    def parse(self):
        i = 0
        while i < self.n:
            word = self.at(i)
            if word == "import" and ID.fullmatch(self.at(i + 1)):
                j = i + 1
                parts = [self.at(j)]
                while self.at(j + 1) == "." and ID.fullmatch(self.at(j + 2)):
                    j += 2
                    parts.append(self.at(j))
                if self.at(j + 1) == "as" and ID.fullmatch(self.at(j + 2)):
                    j += 2
                s = self.symbol(j, "module", "import " + ".".join(parts))
                self.imports[s.name] = (tuple(parts), s)
                i = j + 1
                continue
            if word not in ("fn", "enum", "struct", "interface", "impl") or not ID.fullmatch(self.at(i+1)):
                i += 1
                continue
            if word == "fn":
                s, i = self.fn_header(i)
                self.decls[s.name] = s
                continue
            public = self.at(i-1) in ("pub", "export")
            name, j = self.type_at(i+1)
            base, params = split_type(name)
            detail = ("pub " if public else "") + word + " " + name
            if word == "impl":
                if self.at(j) == "for" and ID.fullmatch(self.at(j+1)):
                    name, j = self.type_at(j+1)
                    base, params = split_type(name)
                    detail += " for " + name
                s = self.symbol(i, "impl", detail)
                s.name = detail
                self.impls.append(s)
            else:
                s = self.symbol(i+1, word, detail, params=tuple(params), public=public)
                self.decls[base] = s
            if self.at(j) == "{":
                end = self.mates.get(j, self.n)
                s.body = (j, end)
                if word in ("interface", "impl"):
                    k = j + 1
                    while k < end:
                        if self.at(k) == "fn" and ID.fullmatch(self.at(k+1)):
                            method, k = self.fn_header(k, name)
                            s.members[method.name] = method
                        else:
                            k += 1
                    if word == "impl":
                        self.methods.setdefault(base, {}).update(s.members)
                else:
                    kind = "field" if word == "struct" else "variant"
                    s.members = self.bindings(j+1, end, kind, base)
                j = end + 1
            s.span = self.span(self.start(i - int(public)), self.end(j - 1))
            i = j


def read_source(path, documents):
    if str(path) in documents:
        return documents[str(path)]
    try:
        if path.is_file() and not path.is_symlink():
            with path.open("rb") as stream:
                raw = stream.read(MAX_SOURCE + 1)
            if len(raw) <= MAX_SOURCE:
                return raw.decode("utf-8")
    except (OSError, UnicodeError):
        pass
    return ""


@lru_cache(maxsize=16)
def declarations(path, code):
    return Unit(code, path).decls


def beneath(directory, parts):
    # All path components are from identifier tokens, never path expressions.
    path = directory
    for part in parts:
        if len(part) > 64:
            return None
        path = path / part
        if path.is_symlink():
            return None
    return path


class Project:
    def __init__(self, unit, documents):
        self.unit, self.docs = unit, documents
        self.root, self.deps = unit.path.parent, {}
        self.mod = {}
        self.types = {}
        for parent in unit.path.parents:
            mf = parent / "Eggfile"
            toml = parent / "Egg.toml"
            if mf.is_file() or toml.is_file() or str(mf) in documents or str(toml) in documents:
                self.root = parent / "src"
                code = read_source(mf, documents)
                if code:
                    tokens = [m[0] for m in TOKEN.finditer(code) if m.lastgroup != "comment"]
                    names = [tokens[i+1].strip('"') for i, t in enumerate(tokens[:-1]) if t == "use"]
                else:
                    code = read_source(toml, documents)
                    table = code.partition("[dependencies]")[2].partition("\n[")[0]
                    names = re.findall(r"(?m)^\s*([a-z][a-z0-9-]*)\s*=", table)
                for name in names[:128]:
                    if re.fullmatch("[a-z][a-z0-9-]{0,63}", name):
                        path = beneath(parent, [".egg", "deps", name, "src", "lib.kun"])
                        self.deps[name.replace("-", "_")] = path
                break

    def files(self, parts):
        if parts in BUNDLED:
            name = parts[-1]
            yield LIB / (name + ".kun")
            if name in ("csv", "string"):
                yield LIB / (name + "-result.kun")
        elif len(parts) == 1 and parts[0] in self.deps:
            if self.deps[parts[0]]:
                yield self.deps[parts[0]]
        elif parts and len(parts) <= 64 and parts[0] not in ("std", "chicken"):
            if parts[0] == "local":
                parts = parts[1:]
            if parts and not self.root.is_symlink():
                path = beneath(self.root, [*parts[:-1], parts[-1] + ".kun"])
                if path:
                    yield path

    def exports(self, parts):
        if parts not in self.mod:
            result = {}
            scheduler = {}
            for path in self.files(parts):
                symbols = declarations(path, read_source(path, self.docs))
                if parts == ("std", "async"):
                    scheduler = symbols
                for s in symbols.values():
                    if parts in BUNDLED:
                        module = parts[-1]
                        if s.kind == "struct":
                            self.types[s.name] = s
                        prefix = ("col" if module == "collections" else module) + "_"
                        if not s.name.startswith(prefix):
                            continue
                        name = s.name[len(prefix):]
                        if name in API[module].split():
                            detail = s.detail.replace("fn " + prefix, "fn " + module + ".", 1)
                            result[name] = replace(s, name=name, detail=detail)
                    elif s.kind == "fn" and s.public:
                        result[s.name] = s
            if parts == ("std", "async") and "async" in API:
                for key, sig in SUSPEND.items():
                    body = scheduler.get("async_delay" if key == "sleep_ms" else "async_watch")
                    result[key] = Symbol(key, "fn", "await async." + sig, sig.partition(" -> ")[2],
                                         location=body.location if body else None)
            self.mod[parts] = result
        return self.mod[parts]

    def suggest_import(self, parts):
        names = set()
        if not parts:
            names = {"std", "chicken", "local", *self.deps.keys()}
        elif parts[0] in ("std", "chicken"):
            names = {n for root, n in BUNDLED if parts == (root,)}
        elif len(parts) < 64 and not self.root.is_symlink():
            path = beneath(self.root, parts[1:] if parts[0] == "local" else parts)
            if path:
                try:
                    for child in islice(path.iterdir(), 512):
                        if child.is_symlink() or child == self.unit.path:
                            continue
                        if child.is_dir():
                            names.add(child.name)
                        elif child.suffix == ".kun" and child.is_file():
                            names.add(child.stem)
                except OSError:
                    pass
                for key in self.docs:
                    child = Path(key)
                    if child != self.unit.path and child.parent == path and child.suffix == ".kun":
                        names.add(child.stem)
        return {k: Symbol(k, "module", "import " + ".".join(parts + (k,)))
                for k in names if ID.fullmatch(k)}


class Context:
    def __init__(self, text, path, line, character, documents):
        self.u = u = Unit(text, path)
        self.pos = u.offset(line, character)
        self.excluded = any(a < self.pos < b or (self.pos == b and not closed)
                            for a, b, closed in u.excluded)
        self.i = 0
        while self.i < u.n and u.end(self.i) <= self.pos:
            self.i += 1
        # A cursor at the end of a word still addresses that word, except at
        # the first character of an adjacent identifier.
        if self.i and u.end(self.i-1) == self.pos and ID.fullmatch(u.at(self.i-1)):
            self.i -= 1
        self.word = (u.at(self.i) if u.start(self.i) <= self.pos <= u.end(self.i)
                     and ID.fullmatch(u.at(self.i)) else "")
        self.project = Project(u, documents)
        self.env = CATALOG.copy()
        self.imports = u.imports.copy()
        implied = {"random":"math", "json":"string", "http":"net", "datetime":"os", "async":"os"}
        for src, dependency in implied.items():
            if ("std", src) in [p for p, _ in self.imports.values()]:
                self.imports.setdefault(dependency, (("std", dependency),
                    Symbol(dependency, "module", "import std." + dependency)))
        for alias, (parts, s) in self.imports.items():
            self.env[alias] = s
            if parts in BUNDLED:
                self.project.exports(parts)
        self.env.update(self.project.types)
        self.env.update(u.decls)
        self.matches = {}
        for s in u.decls.values():
            if s.kind == "enum":
                self.env.update(s.members)
        self.constraints = {}
        for s in u.functions:
            lo, hi = s.body
            if lo and u.start(lo) < self.pos <= u.start(hi):
                self.env.update(s.members)
                self.constraints.update(s.constraints)
                for param in s.params:
                    self.env[param] = Symbol(param, "type", param, param)
                self.locals(lo, self.i)
                break

    def fields(self, typ):
        base, args = split_type(typ)
        if base in METHODS and args:
            items = (callable_symbol(substitute(sig, ["T"], args[-1:]), "method")
                     for sig in METHODS[base])
            return {s.name: s for s in items}
        if base in ("Option", "Result"):
            names = ("Some", "None") if base == "Option" else ("Ok", "Err")
            return {n: replace(CATALOG[n], typ=args[k] if k < len(args) else "",
                               detail=substitute(CATALOG[n].detail, ["T", "E"], args))
                    for k, n in enumerate(names)}
        base = self.constraints.get(base, base)
        record = self.u.decls.get(base) or self.project.types.get(base)
        if record and record.kind in ("struct", "enum", "interface"):
            members = dict(record.members)
            members.update({k: v for k,v in self.u.methods.get(base, {}).items() if v.receiver})
            if not args:
                return members
            return {k: replace(v, detail=substitute(v.detail, record.params, args),
                               typ=substitute(v.typ, record.params, args))
                    for k, v in members.items()}
        return {}

    def members(self, receiver):
        if receiver in self.imports:
            return self.project.exports(self.imports[receiver][0])
        decl = self.env.get(receiver)
        if decl and decl.kind == "var":
            return self.fields(decl.typ)
        if decl and decl.kind in ("enum", "type"):
            return decl.members
        if decl and decl.kind == "struct":
            return {k: v for k,v in self.u.methods.get(receiver, {}).items() if not v.receiver}
        return {}

    def expr_start(self, end):
        """Find the start of a simple receiver, e.g. Chicken.hatch(3)."""
        u = self.u
        i = end
        while i >= 0 and end - i < 256:
            if u.at(i) == "?":
                i -= 1
            if u.at(i) == ")":
                i = u.mates.get(i, i) - 1
            if u.at(i) == ">":
                depth = 1
                i -= 1
                while depth and i >= 0 and end-i < 256:
                    depth += (u.at(i) == ">") - (u.at(i) == "<")
                    i -= 1
            if not ID.fullmatch(u.at(i)):
                return end
            if u.at(i-1) != ".":
                return i
            i -= 2
        return end

    def dotted(self):
        u = self.u
        end = self.i-2
        start = self.expr_start(end)
        if start == end:
            return self.members(u.at(end))
        return self.fields(self.infer(start, end+1))

    def infer(self, i, limit=None, depth=0):
        """Infer a declaration without running the user program."""
        u = self.u
        if depth > 6 or i < 0 or i >= u.n:
            return ""
        limit = u.n if limit is None else limit
        first = u.at(i)
        if first in ("-", "new", "spawn"):
            return self.infer(i+1, limit, depth+1)
        if first == "await":
            handle = self.env.get(u.at(i+1))
            return (handle.awaited if handle and handle.awaited else
                    self.infer(i+1, limit, depth+1))
        if first.startswith('"'):
            return "string"
        if first[:1].isdigit():
            return "float" if "." in first else ("uint" if first.endswith("u") else "int")
        if first == "!":
            return "bool"
        if first == "[":
            if u.at(i+1) == "]":
                return ""
            element = self.infer(i+1, limit, depth+1)
            return "List<" + element + ">" if element else ""
        if first == "array":
            return {"string": "strs"}.get(u.at(i+2), u.at(i+2) + "s")
        if first == "(" and u.at(u.mates.get(i, u.n)+1) == "=>" and u.at(i+2) == ":":
            param, _ = u.type_at(i+3)
            body = u.mates[i]+2
            result = param if u.at(body) == u.at(i+1) else self.infer(body, limit, depth+1)
            return "Fn<" + param + ", " + (result or param) + ">"
        if u.at(i+1) == "=>":
            return ""
        if not ID.fullmatch(first):
            return ""
        typ, j = u.type_at(i)
        decl = self.env.get(first)
        if not decl:
            return ""
        if decl.kind == "variant" and "." in decl.detail:
            return decl.detail.split(".")[0]
        if decl.kind != "struct" and not (decl.kind == "type" and "<" in typ):
            substitutions = split_type(typ)[1]
            if decl.params and not substitutions and u.at(j) == "(" and u.at(j+1) != ")":
                # Shallow call inference for e.g. identity(x) and head(xs).
                actual = self.infer(j+1, limit, depth+1)
                param = next(iter(decl.members.values()), None)
                if param and actual:
                    if param.typ == decl.params[0]:
                        substitutions = [actual]
                    elif split_type(param.typ)[1] == [decl.params[0]]:
                        substitutions = split_type(actual)[1][:1]
            typ = substitute(decl.typ, decl.params, substitutions)
        for _ in range(24):
            if j >= limit:
                break
            if u.at(j) == "(":
                base, args = split_type(typ)
                if base == "Fn" and args and decl.kind == "var" and j == i+1:
                    typ = args[-1]
                j = u.mates.get(j, u.n)+1
            elif u.at(j) == "." and j+1 < limit:
                fields = self.members(first) if j == i+1 else self.fields(typ)
                item = fields.get(u.at(j+1))
                if not item:
                    return ""
                if item.name == "map" and typ.startswith("List<") and u.at(j+2) == "(":
                    _, elements = split_type(typ)
                    value = elements[0] if elements else ""
                    callback = self.env.get(u.at(j+3))
                    if u.at(j+4) == "=>":
                        if u.at(j+5) != u.at(j+3):
                            value = self.infer(j+5, u.mates.get(j+2,u.n), depth+1) or value
                    elif callback and callback.typ.startswith("Fn<"):
                        args = split_type(callback.typ)[1]
                        value = args[-1] if args else value
                    typ = "List<" + value + ">"
                elif item.kind != "variant":
                    typ = item.typ
                j += 2
            elif u.at(j) == "?":
                base, args = split_type(typ)
                typ = args[0] if args and base in ("Result", "Option") else ""
                j += 1
            else:
                break
        return typ

    def for_var(self, i, target):
        u = self.u
        if not ID.fullmatch(u.at(i+1)) or u.at(i+2) != "in":
            return
        j = i+3
        while j < min(i+256, u.n) and u.at(j) not in ("{", "}", ";"):
            j += 1
        if u.at(j) != "{" or (target!=i+1 and not j <= target <= u.mates.get(j,u.n)):
            return
        seq = self.infer(i+3,j)
        base, args = split_type(seq)
        element = {"ints":"int","uints":"uint","floats":"float","bools":"bool",
                   "strs":"string","bytes":"byte","string":"byte","chs":"ch"}.get(base, "")
        if base == "List" and args:
            element = args[0]
        if any(u.at(k) == ".." for k in range(i+3,j)):
            element = "int"
        key = u.at(i+1)
        self.env[key] = u.symbol(i+1,"var",key+(": "+element if element else ""),element)

    def lambda_var(self, i, target):
        u = self.u
        param = i-1
        if u.at(param) == ")" and param in u.mates:
            param = u.mates[param]+1
        key = u.at(param)
        if not ID.fullmatch(key) or u.parents[i] in self.matches:
            return
        # A one-expression lambda ends at its containing separator.
        j = i+1
        while j < target:
            if u.at(j) in (")", ",", ";", "}"):
                return
            j = u.mates.get(j,j)+1 if u.at(j) in ("(", "[") else j+1
            if j <= target and "\n" in u.text[u.end(j-1):min(self.pos,u.start(j))]:
                return
        element = ""
        if u.at(param+1) == ":":
            element, _ = u.type_at(param+2)
        elif u.at(i-2) == "=":
            for k in range(i-3, max(i-64,-1), -1):
                if u.at(k) == "Fn":
                    args = split_type(u.type_at(k)[0])[1]
                    if args:
                        element = args[0]
                    break
                if u.at(k) in ("let",";","{"):
                    break
        elif u.at(i-3) in ("map","filter") and u.at(i-4) == ".":
            seq = self.infer(self.expr_start(i-5),i-4)
            args = split_type(seq)[1]
            if args:
                element = args[0]
        self.env[key] = u.symbol(param,"var",key+(": "+element if element else ""),element)

    def locals(self, lo, target):
        """Parameters and earlier lets in this function, plus active arm binders."""
        u = self.u
        i = lo + 1
        while i <= target and i < u.n:
            name = u.at(i)
            if i == target and ID.fullmatch(name):
                if u.at(i+1) == "=>":
                    self.lambda_var(i+1, target)
                elif u.at(i-1) == "(" and u.at(i+1) == ":":
                    arrow = u.mates.get(i-1,u.n)+1
                    if u.at(arrow) == "=>":
                        self.lambda_var(arrow, target)
            if name == "for" and i < target:
                self.for_var(i, target)
            elif name == "=>" and i < target:
                self.lambda_var(i, target)
            elif name == "let" and ID.fullmatch(u.at(i+1)) and i < target:
                parent = u.parents[i]
                if parent > lo and u.mates.get(parent, u.n) < target:
                    i += 1
                    continue
                key = u.at(i+1)
                typ = ""
                if u.at(i+2) == ":":
                    typ, _ = u.type_at(i+3)
                elif u.at(i+2) == "=":
                    typ = self.infer(i+3)
                info = "let " + key + (": " + typ if typ else "")
                awaited = ""
                if u.at(i+3) == "spawn":
                    awaited, typ = typ, ""
                    info = "let " + key + " = spawn " + u.at(i+4) + "(...)"
                    if awaited:
                        info += "   await → " + awaited
                self.env[key] = u.symbol(i+1, "var", info, typ, awaited=awaited)
            elif name == "match":
                j = i + 1
                while j < min(u.n, i+256) and u.at(j) not in ("{", ";", "}", "match"):
                    j += 1
                if u.at(j) == "{" and j <= target <= u.mates.get(j, u.n):
                    self.matches[j] = self.fields(self.infer(i+1))
            elif name == "(" and u.at(i+2) == ")" and u.at(i+3) == "=>" and i < target:
                key = u.at(i+1)
                parent = u.parents[i]
                if key != "_" and ID.fullmatch(key) and parent in self.matches:
                    j = i+4
                    if u.at(j) == "{":
                        active = target <= u.mates.get(j, u.n)
                    else:
                        # Single-statement arms end on an outer comma, semicolon
                        # or newline. Argument separators are inside parentheses.
                        active = True
                        while j < target:
                            if u.parents[j] == parent and u.at(j) in (",", ";", "}"):
                                active = False
                                break
                            j = u.mates.get(j, j) + 1 if u.at(j) in ("(", "[") else j+1
                            if j <= target and "\n" in u.text[u.end(j-1):min(self.pos, u.start(j))]:
                                active = False
                                break
                    if active:
                        branch = self.matches[parent].get(u.at(i-1))
                        typ = branch.typ if branch else ""
                        self.env[key] = u.symbol(i+1, "var", key + (": " + typ if typ else ""), typ)
            i += 1

    def import_path(self):
        i, names = self.i-1, []
        while self.u.at(i) == "." and ID.fullmatch(self.u.at(i-1)):
            names.append(self.u.at(i-1))
            i -= 2
        if self.u.at(i) == "import" and "\n" not in self.u.text[self.u.end(i):self.pos]:
            return tuple(reversed(names))
        return None

    def options(self):
        parts = self.import_path()
        if parts is not None:
            return self.project.suggest_import(parts)
        prev = self.u.at(self.i - 1)
        if prev == ".":
            return self.dotted()
        if prev == ")" and self.i > 0:
            base, _ = split_type(self.infer(self.expr_start(self.i-1), self.i))
            if base in ("Result", "Option"):
                return dict(self.env, **{"?":Symbol("?", "keyword", "propagate "+base)})
        if prev == "impl" or (prev == "for" and self.u.at(self.i-3) == "impl"):
            return {k:s for k,s in self.env.items() if s.kind in ("struct","interface")}
        if prev in (":", "->", "new"):
            kinds = ("struct",) if prev == "new" else ("struct", "enum", "interface", "type")
            result = {k: s for k, s in self.env.items() if s.kind in kinds}
            if prev != "new":
                result["string"] = CATALOG["string"]  # std.string and string coexist
            return result
        parent = self.u.parents[self.i]
        if parent in self.matches and prev in ("{", ",", "}"):
            variants = self.matches[parent]
            if variants and all(s.kind == "variant" for s in variants.values()):
                return variants
        return self.env

    def resolve(self):
        if self.excluded or not self.word:
            return None
        parts = self.import_path()
        if parts is not None:
            parts += (self.word,)
            for module in self.project.files(parts):
                if str(module) in self.project.docs or module.is_file():
                    loc = dict(uri=module.as_uri(), range=self.u.span(0, 0))
                    return Symbol(self.word, "module", "import " + ".".join(parts), location=loc)
            return None
        if self.u.at(self.i-1) == ".":
            return self.dotted().get(self.word)
        if self.u.at(self.i-1) in (":", "->") and self.word in TYPES:
            return CATALOG[self.word]
        return self.u.definitions.get(self.i) or self.env.get(self.word)


def complete(text, path, line, character, documents):
    ctx = Context(text, path, line, character, documents)
    if ctx.excluded:
        return []
    lo = ctx.u.start(ctx.i) if ctx.word else ctx.pos
    hi = ctx.u.end(ctx.i) if ctx.word else ctx.pos
    prefix = text[lo:ctx.pos]
    span = ctx.u.span(lo, hi)
    items = []
    for name, s in sorted(ctx.options().items()):
        if not name.startswith(prefix):
            continue
        items.append(dict(label=name, kind=_CK[s.kind], detail=s.detail, insertText=name,
                          textEdit=dict(range=span, newText=name)))
    return items


def hover(text, path, line, character, documents):
    ctx = Context(text, path, line, character, documents)
    if not ctx.excluded and not ctx.word:
        u = ctx.u
        for i in (ctx.i, ctx.i-1):
            if u.at(i) == "?" and u.start(i) <= ctx.pos <= u.end(i):
                return dict(contents=dict(kind="markdown",
                            value="取出成功值，遇到失败时从当前函数提前返回。"),
                            range=u.span(u.start(i),u.end(i)))
    s = ctx.resolve()
    if not s:
        return None
    value = "```kun\n" + s.detail + "\n```"
    return dict(contents=dict(kind="markdown", value=value),
                range=ctx.u.span(ctx.u.start(ctx.i), ctx.u.end(ctx.i)))


def definition(text, path, line, character, documents):
    s = Context(text, path, line, character, documents).resolve()
    return s.location if s else None


def symbols(text, path):
    unit = Unit(text, path)
    return [s.outline() for s in sorted([*unit.decls.values(), *unit.impls],
            key=lambda symbol: tuple(symbol.span["start"].values()))]

