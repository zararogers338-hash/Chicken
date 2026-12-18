"""Expansion of Kun methods, finite interfaces, closures, loops and propagation.

The result is normal Kun code. Only the self-hosted frontend emits HCL and the
same type checker, KFC roots, VM, native backend and object binder are reused.
"""

import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kun_fmt import _classify, _lex

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "bin/kun-front-core"


class Error(ValueError):
    def __init__(self, line, message, code=900):
        super().__init__(message)
        self.line, self.code = line, code


class Node(str):
    def __new__(cls, value, line=1, children=None):
        v = super().__new__(cls, value)
        v.line = line
        v.parts = children
        return v


def tokens(source):
    stack = [Node("", 1, [])]
    for tok in _classify(list(_lex(source))):
        if tok.kind == "comment":
            continue
        val = tok.text
        if val in "({[" or tok.kind == "open":
            if len(stack) > 96:
                raise Error(tok.line, "nesting exceeds 96 groups")
            group = Node(val + {"(": ")", "{": "}", "[": "]", "<": ">"}[val], tok.line, [])
            stack[-1].parts.append(group)
            stack.append(group)
        elif val in ")}]" or tok.kind == "close":
            if len(stack) == 1 or stack[-1][1] != val:
                raise Error(tok.line, "unmatched " + val)
            stack.pop()
        else:
            stack[-1].parts.append(Node(val, tok.line))
    if len(stack) > 1:
        raise Error(stack[-1].line, "unclosed " + stack[-1][0])
    return stack[0].parts


def text(nodes, sep=" "):
    def encode(t):
        if getattr(t, "parts", None) is None:
            return str(t)
        return t[0] + text(t.parts, sep) + t[1]

    return sep.join(encode(t) for t in nodes)


def split(t, separator=","):
    values = []
    last = 0
    for i, w in enumerate(t):
        if w == separator:
            values.append(t[last:i])
            last = i + 1
    if last < len(t):
        values.append(t[last:])
    return values


def types(s):
    if "<" not in s or not s.endswith(">"):
        return []
    body = s[s.index("<") + 1 : -1]
    out = []
    start = level = 0
    for i, x in enumerate(body):
        if x == "<":
            level += 1
        if x == ">":
            level -= 1
        if x == "," and level == 0:
            out.append(body[start:i])
            start = i + 1
    return out + [body[start:]]


def typename(t):
    return text(t, "")


def base(name):
    return name.partition("<")[0]


def subst(s, mapper):
    return re.sub(r"\b\w+\b", lambda m: mapper.get(m[0], m[0]), s)


def lines_of(t):
    """Preserve statement boundaries, including comma-free fields and match arms."""
    output = ""
    prev = 0
    for x in t:
        if x.line != prev and prev:
            output += "\n"
        if x.parts is None:
            output += x + " "
        else:
            output += x[0] + lines_of(x.parts) + x[1] + " "
        prev = x.line
    return output.strip()


def entries(t, match=False):
    i = 0
    while i < len(t):
        if t[i] in (";", ","):
            i += 1
            continue
        start = i
        if not match and t[i] in ("if", "for", "match", "while"):
            try:
                i = t.index("{}", i) + 1
                while i < len(t) and t[i] == "else":
                    i = t.index("{}", i) + 1
            except ValueError:
                raise Error(t[start].line, "expected block")
        else:
            i += 1
            while i < len(t):
                if t[i] in (",", ";") or (
                    t[i].line != t[i - 1].line
                    and t[i - 1] not in ("=>", ".", ",", "=", "+", "-", "*", "/", "&&", "||")
                    and t[i] not in (".", "?", "=>")
                ):
                    break
                i += 1
        yield t[start:i]


@dataclass
class Function:
    name: str
    args: list
    result: str
    body: list
    line: int
    typevars: dict
    pub: bool = False
    receiver: bool = False

    def signature(self):
        return ([v for _, v in self.args[1:]], self.result)


def function(header, body, owner="", pub=False):
    n = header[0].line
    if len(header) < 3 or header[0] != "fn" or "()" not in header:
        raise Error(n, "expected fn declaration")
    name = header[1]
    tv = {}
    if header[2] == "<>":
        for item in split(header[2].parts):
            if len(item) not in (1, 3) or (len(item) == 3 and item[1] != ":") or item[0] in tv:
                raise Error(n, "invalid type parameter")
            tv[str(item[0])] = str(item[2]) if len(item) == 3 else ""
    j = header.index("()")
    args = []
    for i, part in enumerate(split(header[j].parts)):
        if i == 0 and part == ["self"] and owner:
            args.append(("self", owner))
        elif len(part) >= 3 and part[1] == ":":
            args.append((str(part[0]), typename(part[2:])))
        else:
            raise Error(n, "expected a typed argument or self")
    result = typename(header[j + 2 :]) if header[j + 1 : j + 2] == ["->"] else ""
    if header[j + 1 :] and not result:
        raise Error(n, "invalid return type")
    return Function(
        str(name), args, result, body, n, tv, pub, bool(owner and args and args[0][0] == "self")
    )


class Unit:
    def __init__(self, src):
        self.source = src
        self.used = set(re.findall(r"\b\w+\b", src))
        self.counter = 0
        self.headers = []
        self.records = []
        self.funcs = {}
        self.hooks = {}
        self.fields = {}
        self.interfaces = {}
        self.implementations = {}
        self.variants = {}
        self.alias = {}
        self.fns = []
        self.defs = []
        self.specialized = {}
        self.lambdas = {}
        self.lib = {}
        self.scan(tokens(src))
        self.check_interfaces()

    def name(self, prefix="kz"):
        while True:
            self.counter += 1
            value = prefix + str(self.counter)
            if value not in self.used:
                self.used.add(value)
                return value

    def scan(self, t):
        i = 0
        while i < len(t):
            if t[i] == ";":
                i += 1
                continue
            line = t[i].line
            if t[i] == "import":
                j = i + 1
                while j < len(t) and t[j].line == line and t[j] != ";":
                    j += 1
                self.headers.append((line, text(t[i:j])))
                i = j
                continue
            pub = t[i] == "pub"
            if pub:
                i += 1
            try:
                j = t.index("{}", i)
            except ValueError:
                raise Error(line, "declaration requires a body")
            sig = t[i:j]
            kind, name = sig[:2]
            body = t[j].parts
            i = j + 1
            if kind == "fn":
                f = function(sig, body, pub=pub)
                if f.name in self.funcs:
                    raise Error(line, "duplicate function " + f.name)
                self.funcs[f.name] = f
                if not any(f.typevars.values()):
                    self.fns.append(f)
            elif kind in ("struct", "enum"):
                if kind == "struct":
                    if len(sig) == 2 and name[0].isupper():
                        self.alias[str(name)] = self.name()
                    self.fields[str(name)] = {
                        str(a[0]): typename(a[2:]) for a in entries(body) if len(a) > 2 and a[1] == ":"
                    }
                self.records.append((line, lines_of(sig + [t[j]])))
            elif kind == "interface":
                if len(sig) != 2 or not name[0].isupper() or name in self.interfaces:
                    raise Error(
                        line, "expected a unique interface name beginning with a capital letter", 901
                    )
                methods = {}
                for part in entries(body):
                    f = function(part, [], str(name))
                    if not f.receiver or f.name in methods or f.typevars:
                        raise Error(f.line, "interface methods need self and a unique name", 901)
                    methods[f.name] = f
                if not methods:
                    raise Error(line, "empty interface", 901)
                self.interfaces[str(name)] = (line, methods)
            elif kind == "impl":
                trait = ""
                if len(sig) == 4 and sig[2] == "for":
                    trait = str(name)
                    name = sig[3]
                elif len(sig) != 2:
                    raise Error(line, "expected impl Type or impl Interface for Type", 901)
                owner = str(name)
                declared = {}
                k = 0
                while k < len(body):
                    if body[k] == ";":
                        k += 1
                        continue
                    try:
                        l = body.index("{}", k)
                    except ValueError:
                        raise Error(body[k].line, "method requires a body", 901)
                    f = function(body[k:l], body[l].parts, owner)
                    if f.typevars:
                        raise Error(f.line, "method-local generic parameters are not supported", 901)
                    key = (owner, f.name)
                    if key in self.hooks:
                        raise Error(f.line, "duplicate method " + f.name, 901)
                    self.hooks[key] = declared[f.name] = f
                    f.name = self.name("kzm")
                    self.fns.append(f)
                    k = l + 1
                if trait:
                    key = (trait, owner)
                    if key in self.implementations:
                        raise Error(line, "duplicate interface implementation", 901)
                    self.implementations[key] = (line, declared)
            else:
                raise Error(line, "expected a type, function, interface or implementation")

    def check_interfaces(self):
        for (owner, method), f in self.hooks.items():
            if owner not in self.fields:
                raise Error(f.line, "method requires a local struct: " + owner, 901)
        for (trait, owner), (line, declared) in self.implementations.items():
            if trait not in self.interfaces:
                raise Error(line, "unknown interface " + trait, 902)
            required = self.interfaces[trait][1]
            for name, spec in required.items():
                f = declared.get(name)
                if not f or not f.receiver or f.signature() != spec.signature():
                    raise Error(
                        line, f"{owner} must implement {trait}.{name} with its declared signature", 902
                    )
            if set(declared) - set(required):
                raise Error(line, "unexpected interface method", 902)
        for trait, (line, methods) in self.interfaces.items():
            implementations = [owner for t, owner in self.implementations if t == trait]
            if not implementations:
                raise Error(line, trait + " has no implementation in this module", 902)
            arms = []
            for owner in implementations:
                v = self.name("KzV")
                self.variants[trait, owner] = v
                arms.append(f"{v}({owner})")
            self.records.append((line, "enum " + trait + " { " + ", ".join(arms) + " }"))
            for name, f in methods.items():
                f.name = self.name("kzd")
                self.hooks[trait, name] = f
                signature = ", ".join(n + ": " + t for n, t in f.args)
                args = "".join(", " + n for n, _ in f.args[1:])
                value = self.name()
                code = (
                    f"fn {f.name}({signature})"
                    + (" -> " + f.result if f.result else "")
                    + " { match self { "
                )
                for owner in implementations:
                    v = self.variants[trait, owner]
                    dest = self.hooks[owner, name].name
                    code += (
                        f"{v}({value}) => "
                        + ("{ return " if f.result else "{ ")
                        + f"{dest}({value}{args})"
                        + " }, "
                    )
                self.defs.append((f.line, code.rstrip(", ") + " } }"))
        for f in self.funcs.values():
            for constraint in f.typevars.values():
                if constraint and constraint not in self.interfaces:
                    raise Error(f.line, "unknown generic constraint " + constraint, 903)
            if any(f.typevars.values()) and f.pub:
                raise Error(f.line, "generic exports require a concrete wrapper", 903)

    def library(self, prefix, method):
        if prefix not in self.lib:
            all_names = {}
            if re.fullmatch("[a-z_][a-z_0-9]*", prefix):
                for suffix in (".kun", "-result.kun"):
                    path = ROOT / "stdlib/kun" / (prefix + suffix)
                    if path.is_file():
                        data = path.read_text(encoding="utf8")
                        for n, ret in re.findall(
                            r"(?m)^fn\s+\w+?_(\w+)\([^\n)]*\)\s*->\s*([^{}\n]+)", data
                        ):
                            all_names[n] = ret.replace(" ", "")
            self.lib[prefix] = all_names
        return self.lib[prefix].get(method, "")

    def cast(self, code, actual, want, line):
        if want in self.interfaces and want != actual:
            tag = self.variants.get((want, actual))
            if not tag:
                raise Error(line, f"{actual or 'expression'} does not implement {want}", 902)
            return f"{want}.{tag}({code})"
        return code

    def specialize(self, f, args, explicit, line):
        if not f.typevars:
            return f, {}, ""
        if explicit and len(explicit) != len(f.typevars):
            raise Error(line, "wrong number of type arguments", 903)
        mapping = dict(zip(f.typevars, explicit))

        def unify(need, have):
            if not have:
                return
            if need in f.typevars:
                if need in mapping and mapping[need] != have and not explicit:
                    raise Error(line, "conflicting inferred types for " + need, 903)
                mapping.setdefault(need, have)
            elif base(need) == base(have):
                for a, b in zip(types(need), types(have)):
                    unify(a, b)

        for (_, need), (_, have) in zip(f.args, args):
            unify(need, have)
        for v, trait in f.typevars.items():
            if v not in mapping:
                raise Error(line, "cannot infer " + v + "; supply explicit type arguments", 903)
            if trait and (trait, mapping[v]) not in self.implementations:
                raise Error(line, mapping[v] + " does not satisfy " + trait, 903)
        names = [mapping[v] for v in f.typevars]
        if not any(f.typevars.values()):
            return f, mapping, "<" + ",".join(names) + ">"
        key = (f.name, *names)
        if key not in self.specialized:
            if len(self.specialized) >= 64:
                raise Error(line, "too many constrained instances", 903)
            concrete = Function(
                self.name("kzg"),
                [(n, subst(t, mapping)) for n, t in f.args],
                subst(f.result, mapping),
                f.body,
                f.line,
                {},
            )
            concrete.mapping = mapping
            self.specialized[key] = concrete
            self.fns.append(concrete)
        return self.specialized[key], mapping, ""

    def closure_type(self, typ):
        if typ not in self.lambdas:
            self.lambdas[typ] = (self.name("KzFn"), self.name("kzinvoke"), [])
        return self.lambdas[typ]

    def emit(self):
        defined = []
        for fn in self.fns:
            defined.extend(Body(self, fn).compile())
        for typ, (name, dispatch, values) in self.lambdas.items():
            if not values:
                raise Error(1, "closure signature has no value in this module", 905)
            a, b = types(typ)
            variants = ", ".join(v + "(" + record + ")" for v, record, _ in values)
            self.records.append((1, f"enum {name} " + "{ " + variants + " }"))
            arms = ", ".join(v + "(env) => return " + invoke + "(env, value)" for v, _, invoke in values)
            self.defs.append(
                (
                    1,
                    f"fn {dispatch}(closure: {name}, value: {a}) -> {b} "
                    + "{ match closure { "
                    + arms
                    + " } }",
                )
            )
        names = dict(self.alias)

        def translate(match):
            token = match[0]
            if token.startswith('"'):
                return token
            if token.startswith(("Fn<","Fn <")):
                key = token.replace(" ", "")
                if key not in self.lambdas:
                    raise Error(1, "unbound closure type " + key, 905)
                return self.lambdas[key][0]
            return names.get(token, token)

        code = []
        coords = []
        for location, value in self.headers + self.records + self.defs + defined:
            for row in value.split("\n"):
                row = re.sub(r'"(?:\\.|[^"\\])*"|\bFn\s*<\s*\w+\s*,\s*\w+\s*>|\b\w+\b', translate, row)
                code.append(row)
                coords.append(location)
        return "\n".join(code) + "\n", coords


ARRAYS = {
    "ints": "int",
    "uints": "uint",
    "floats": "float",
    "bools": "bool",
    "strs": "string",
    "chs": "ch",
    "bytes": "byte",
}
SCALARS = set(ARRAYS.values())


class Body:
    def __init__(self, unit, fn):
        self.u, self.f = unit, fn
        self.env = dict(fn.args)
        self.mapping = getattr(fn, "mapping", {})
        self.extra = []
        self.guards = []
        self.line = fn.line

    def typ(self, t):
        return subst(typename(t), self.mapping)

    def compile(self):
        f = self.f
        prefix = "pub " if f.pub else ""
        signature = ", ".join(n + ": " + v for n, v in f.args)
        tv = "<" + ",".join(f.typevars) + ">" if f.typevars else ""
        suffix = " -> " + f.result if f.result else ""
        header = f"{prefix}fn {f.name}{tv}({signature}){suffix} " + "{"
        return [(f.line, header)] + self.block(f.body) + [(f.body[-1].line if f.body else f.line, "}")]

    def closure(self, t, expect):
        u = self.u
        param = t[0].parts if t[0] == "()" else t[:1]
        if not param or t[1] != "=>" or len(t) < 3 or (len(param) > 1 and param[1] != ":"):
            raise Error(self.line, "lambda expects one parameter and an expression", 905)
        name = str(param[0])
        args = types(expect)
        a = self.typ(param[2:]) if len(param) > 1 else (args[0] if args else "")
        if not a:
            raise Error(self.line, "annotate lambda parameter as (x: int) or use Fn<int,int>", 905)
        body = t[2:]
        value_type = args[1] if len(args) == 2 else ""

        def variables(seq):
            for item in seq:
                if item.parts is not None:
                    yield from variables(item.parts)
                else:
                    yield str(item)

        seen = set(variables(body))
        captured = [k for k in self.env if k in seen and k != name]
        labels = [u.name() for _ in captured]
        rec = u.name("kzcap")
        fun = u.name("kzfn")
        variant = u.name("KzL")
        envname = u.name()
        if any(base(self.env[k]) == "Fn" for k in captured):
            raise Error(self.line, "capturing another closure is not supported", 905)
        if any(not self.env[k] for k in captured):
            raise Error(self.line, "annotate captured local type", 905)
        fields = ", ".join(f"{l}: {self.env[k]}" for l, k in zip(labels, captured)) or "empty: int"
        u.records.append((self.line, f"struct {rec} " + "{ " + fields + " }"))
        shadow = Body(u, self.f)
        shadow.env = {k: self.env[k] for k in captured}
        shadow.env[name] = a
        shadow.line = self.line
        rhs, ret = shadow.expr(body, value_type)
        if shadow.extra or shadow.guards:
            raise Error(self.line, "lambda body must be a single expression", 905)
        if not ret:
            ret = value_type
        if not ret:
            raise Error(self.line, "cannot infer lambda return type; use Fn<T,U>", 905)
        if a not in SCALARS or ret not in SCALARS:
            raise Error(self.line, "closures accept and return scalar types", 905)
        ty = f"Fn<{a},{ret}>"
        enum, _, choices = u.closure_type(ty)
        choices.append((variant, rec, fun))
        uses = "".join(f"let {k}: {self.env[k]} = {envname}.{l}; " for l, k in zip(labels, captured))
        u.defs.append(
            (
                self.line,
                f"fn {fun}({envname}: {rec}, {name}: {a}) -> {ret} "
                + "{ "
                + uses
                + "return "
                + rhs
                + " }",
            )
        )
        return f"{enum}.{variant}(new {rec}(" + (", ".join(captured) or "0") + "))", ty

    def literal(self, parts, expect):
        u = self.u
        items = [self.expr(x) for x in split(parts)]
        name = u.name()
        kind = types(expect)[0] if expect.startswith("List<") else (items[0][1] if items else "")
        if kind not in SCALARS:
            raise Error(self.line, "list literal needs a scalar element type, e.g. List<int>", 904)
        ty = f"List<{kind}>"
        self.extra.append(f"let {name} = {ty}()")
        for value, item_type in items:
            self.extra.append(f"{name}.push({value})")
        return name, ty

    def pipeline(self, recv, typ, method, arg):
        u = self.u
        element = types(typ)[0]
        if not arg or "," in arg:
            raise Error(self.line, "expected one list callback", 905)
        callback, ct = self.expr(arg, f"Fn<{element},bool>" if method == "filter" else f"Fn<{element}>")
        if base(ct) != "Fn" or len(types(ct)) != 2 or types(ct)[0] != element:
            raise Error(self.line, "callback parameter type must match list elements", 905)
        result = types(ct)[1]
        if method == "filter" and result != "bool":
            raise Error(self.line, "filter requires a boolean result", 905)
        newtype = typ if method == "filter" else "List<" + result + ">"
        dispatch = u.closure_type(ct)[1]
        source, cb, dest, index, item, size = [u.name() for _ in range(6)]
        call = f"{dispatch}({cb}, {item})"
        action = (
            f"if {call} " + "{ " + f"{dest}.push({item})" + " }"
            if method == "filter"
            else f"{dest}.push({call})"
        )
        self.extra.extend(
            [
                f"let {source}: {typ} = {recv}",
                f"let {cb} = {callback}",
                f"let {dest} = {newtype}()",
                f"let {size} = {source}.len()",
                f"let {index} = 0",
                f"while {index} < {size} "
                + "{ "
                + f"let {item} = {source}.get({index}); "
                + action
                + f"; {index} = {index} + 1"
                + " }",
            ]
        )
        return dest, newtype

    def save_operands(self, compiled, previous):
        # A propagated argument exits before later operands, but strictly
        # after earlier ones. Save these before entering the next match arm.
        if previous == len(self.guards):
            return
        before = []
        for i, (code, ty) in enumerate(compiled):
            temp = self.u.name()
            annotation = ": " + ty if ty and not ty.startswith("Fn<") else ""
            before.append(f"let {temp}{annotation} = {code}")
            compiled[i] = (temp, ty)
        self.guards[previous][4][0:0] = before

    def call(self, head, group, expected):
        u = self.u
        explicit = []
        if head and head[-1] == "<>":
            explicit = [self.typ(x) for x in split(head[-1].parts)]
            head = head[:-1]
        if not head:
            raise Error(self.line, "missing function name")
        func = str(head[-1])
        where = str(head[0])
        args = split(group.parts)
        method = len(head) >= 3 and head[-2] == "."
        target = None
        receiver = []
        ty = ""
        callable_name = typename(head)
        if method:
            typed_owner = where in u.fields and len(head) == 3
            if typed_owner:
                recv, owner = where, where
            else:
                recv, owner = self.expr(head[:-2])
            if owner.startswith("List<") and func in ("map", "filter"):
                return self.pipeline(recv, owner, func, group.parts)
            target = u.hooks.get((owner, func))
            if target:
                if bool(typed_owner) == target.receiver:
                    raise Error(self.line, "wrong associated or instance call to " + func, 901)
                if target.receiver:
                    receiver = [(recv, owner)]
                callable_name = target.name
            elif owner in ("json_doc", "csv_table", "http_message"):
                mod = {"json_doc": "json", "csv_table": "csv", "http_message": "http"}[owner]
                callable_name = mod + "." + func
                receiver = [(recv, owner)]
                ty = u.library(mod, func)
            elif base(owner) in ("List", "Map") and types(owner):
                elem = types(owner)[-1]
                ty = {
                    "len": "int",
                    "get": elem,
                    "pop": elem,
                    "try_get": "Option<" + elem + ">",
                    "has": "bool",
                    "remove": "bool",
                }.get(func, "")
                if not re.fullmatch(r"[a-zA-Z_]\w*", recv):
                    var = u.name()
                    self.extra.append(f"let {var}: {owner} = {recv}")
                    recv = var
                callable_name = recv + "." + func
            else:
                if owner in u.fields or owner in u.interfaces:
                    raise Error(self.line, f"{owner} has no method {func}", 901)
                callable_name = recv + "." + func
                ty = u.library(where, func)
        elif head[0] == "new":
            ty = func + ("<" + ",".join(explicit) + ">" if explicit else "")
            callable_name = "new " + func
        elif func in u.interfaces:
            if len(args) != 1:
                raise Error(self.line, "interface conversion expects one object", 902)
            code, have = self.expr(args[0])
            return u.cast(code, have, func, self.line), func
        elif base(self.env.get(func, "")) == "Fn":
            ft = self.env[func]
            if len(args) != 1:
                raise Error(self.line, "closure expects one argument", 905)
            code = self.expr(args[0], types(ft)[0])[0]
            return u.closure_type(ft)[1] + "(" + func + ", " + code + ")", types(ft)[1]
        else:
            target = u.funcs.get(func)
            if func in ("List", "Map", "Option", "Result") and explicit:
                ty = func + "<" + ",".join(explicit) + ">"
            elif func in SCALARS:
                ty = func
            elif func == "array" and args:
                ty = next((k for k, v in ARRAYS.items() if v == typename(args[0])), "")
            elif func == "len":
                ty = "int"
            elif func == "freeze":
                ty = "string"
            elif func in ("hen", "cock", "basket"):
                ty = "ch"
            elif func in ("Ok", "Err", "None", "Some"):
                ty = expected
        compiled = list(receiver)
        for i, item in enumerate(args, len(receiver)):
            hint = target.args[i][1] if target and i < len(target.args) else ""
            if hint in u.interfaces:
                hint = ""
            previous = len(self.guards)
            extra = len(self.extra)
            item_code = self.expr(item, hint)
            if len(self.extra) > extra and compiled:
                raise Error(self.line, "bind list transformations before other arguments", 906)
            self.save_operands(compiled, previous)
            compiled.append(item_code)
        suffix = "<" + ",".join(explicit) + ">" if explicit else ""
        if target:
            target, mapper, suffix = u.specialize(target, compiled, explicit, self.line)
            callable_name = target.name
            ty = subst(target.result, mapper)
            compiled = [
                (u.cast(code, have, subst(target.args[j][1], mapper), self.line), have)
                if j < len(target.args)
                else (code, have)
                for j, (code, have) in enumerate(compiled)
            ]
        return callable_name + suffix + "(" + ", ".join(x for x, _ in compiled) + ")", ty

    def expr(self, t, expect=""):
        if not t:
            return "", ""
        if len(t) >= 2 and t[1] == "=>":
            return self.closure(t, expect)
        if len(t) == 1:
            atom = t[0]
            if atom == "[]":
                return self.literal(atom.parts, expect)
            if atom == "()":
                e, ty = self.expr(atom.parts, expect)
                return "(" + e + ")", ty
            if atom == "{}":
                raise Error(atom.line, "unexpected block")
            val = str(atom)
            if val.startswith('"'):
                return val, "string"
            if val[0].isdigit():
                return val, ("float" if "." in val else "uint" if val.endswith("u") else "int")
            if val in ("true", "false"):
                return val, "bool"
            return self.mapping.get(val, val), self.env.get(val, "")
        for ops in (("||",), ("&&",), ("==", "!="), ("<", ">", "<=", ">="), ("+", "-"), ("*", "/", "%")):
            for i in range(len(t) - 1, 0, -1):
                if t[i] not in ops or t[i - 1] in (
                    "+",
                    "-",
                    "*",
                    "/",
                    "%",
                    "<",
                    ">",
                    "==",
                    "!=",
                    "&&",
                    "||",
                    "<=",
                    ">=",
                ):
                    continue
                a, ta = self.expr(t[:i])
                extra, previous = len(self.extra), len(self.guards)
                b, tb = self.expr(t[i + 1 :])
                if len(self.extra) != extra or (len(self.guards) != previous and t[i] in ("&&", "||")):
                    raise Error(t[i].line, "bind the right-hand computation to a local first", 906)
                saved = [(a, ta)]
                self.save_operands(saved, previous)
                a, ta = saved[0]
                return a + " " + t[i] + " " + b, (
                    "bool" if t[i] not in ("+", "-", "*", "/", "%") else ta or tb
                )
        if t[0] in ("-", "!"):
            body, ty = self.expr(t[1:])
            return t[0] + body, ("bool" if t[0] == "!" else ty)
        if t[-1] == "?":
            value, ty = self.expr(t[:-1])
            k = base(ty) or base(self.f.result)
            if k not in ("Result", "Option") or k != base(self.f.result):
                raise Error(
                    t[-1].line, "? requires a function returning the same Result or Option family", 906
                )
            if k == "Result" and types(ty) and types(ty)[1:] != types(self.f.result)[1:]:
                raise Error(t[-1].line, "incompatible error type for ?", 906)
            v = self.u.name()
            err = self.u.name()
            self.guards.append((value, k, v, err, []))
            return v, (types(ty)[0] if types(ty) else "")
        if t[-1] == "()":
            return self.call(t[:-1], t[-1], expect)
        if t[-1] == "[]":
            left, ty = self.expr(t[:-1])
            idx = self.expr(t[-1].parts)[0]
            if ty.startswith("List<"):
                return left + ".get(" + idx + ")", types(ty)[0]
            return left + "[" + idx + "]", ARRAYS.get(ty, "byte" if ty == "string" else "")
        if t[-2] == ".":
            recv, ty = self.expr(t[:-2])
            return recv + "." + t[-1], self.u.fields.get(ty, {}).get(t[-1], "")
        return text(t), ""

    def simple(self, t):
        lhs = []
        if t[0] == "let":
            if "=" not in t:
                raise Error(self.line, "let needs an initial value")
            i = t.index("=")
            lhs = t[1:i]
            value = t[i + 1 :]
            target = self.typ(lhs[2:]) if len(lhs) > 2 and lhs[1] == ":" else ""
            code, ty = self.expr(value, target)
            code = self.u.cast(code, ty, target, self.line)
            self.env[str(lhs[0])] = target or ty
            return "let " + str(lhs[0]) + (": " + target if target else "") + " = " + code
        if t[0] == "return":
            if len(t) == 1:
                return "return"
            code, ty = self.expr(t[1:], self.f.result)
            return "return " + self.u.cast(code, ty, self.f.result, self.line)
        if "=" in t:
            i = t.index("=")
            left, ty = self.expr(t[:i])
            code, have = self.expr(t[i + 1 :], ty)
            return left + " = " + self.u.cast(code, have, ty, self.line)
        return self.expr(t)[0]

    def loop(self, t):
        if len(t) < 5 or t[2] != "in" or t[-1] != "{}":
            raise Error(self.line, "expected for name in iterable { ... }", 904)
        seq = t[3:-1]
        name = str(t[1])
        idx = self.u.name()
        end = self.u.name()
        if ".." in seq:
            pos = seq.index("..")
            lo, _ = self.expr(seq[:pos])
            hi, _ = self.expr(seq[pos + 1 :])
            prefix = [f"let {idx}: int = {lo}", f"let {end}: int = {hi}"]
            item = idx
            ty = "int"
        else:
            it, kind = self.expr(seq)
            tmp = self.u.name()
            prefix = [f"let {tmp}: {kind} = {it}", f"let {idx} = 0"]
            if kind.startswith("List<"):
                size = tmp + ".len()"
                item = tmp + ".get(" + idx + ")"
                ty = types(kind)[0]
            elif kind in ARRAYS or kind == "string":
                size = "len(" + tmp + ")"
                item = tmp + "[" + idx + "]"
                ty = ARRAYS.get(kind, "byte")
            else:
                raise Error(self.line, "for expects List<T>, an array, a byte string or a..b", 904)
            prefix.append(f"let {end} = {size}")
        row = self.line
        old = self.env.copy()
        self.env[name] = ty
        renamed = self.u.name("kzi")

        def replace(nodes, scope):
            scope = dict(scope)
            result = []
            for i, x in enumerate(nodes):
                if i and nodes[i - 1] == "let":
                    scope[x] = self.u.name("kzv")
                if x.parts is not None:
                    x = Node(x, x.line, replace(x.parts, scope))
                elif x in scope and (not i or nodes[i - 1] != "."):
                    x = Node(scope[x], x.line)
                result.append(x)
            return result

        self.env[renamed] = ty
        result = [(row, x) for x in prefix + [f"while {idx} < {end} " + "{", f"let {renamed} = {item}"]]
        result += self.block(replace(t[-1].parts, {name: renamed}))
        result += [(row, idx + " = " + idx + " + 1"), (row, "}")]
        self.env = old
        return result

    def compound(self, t):
        row = self.line
        if t[0] == "for":
            return self.loop(t)
        k = t.index("{}")
        subject, ty = self.expr(t[1:k])
        if self.guards or self.extra:
            raise Error(row, "bind the control expression to a local first", 906)
        output = [(row, t[0] + " " + subject + " {")]
        if t[0] == "match":
            for arm in entries(t[k].parts, True):
                if "=>" not in arm:
                    raise Error(arm[0].line, "expected => in match")
                j = arm.index("=>")
                output.append((arm[0].line, text(arm[:j]) + " => {"))
                old = self.env.copy()
                variant = arm[j - 2] if j >= 2 else ""
                if j >= 2 and arm[j - 1] == "()" and arm[j - 1].parts:
                    payload = types(ty)
                    if payload:
                        self.env[str(arm[j - 1].parts[0])] = (
                            payload[-1] if variant == "Err" else payload[0]
                        )
                rest = arm[j + 1 :]
                output += self.block(rest[0].parts if len(rest) == 1 and rest[0] == "{}" else rest)
                output.append((arm[0].line, "}"))
                self.env = old
        else:
            output += self.block(t[k].parts)
        output.append((row, "}"))
        if k + 1 < len(t):
            if t[k + 1] != "else":
                raise Error(row, "expected else")
            output.append((row, "else {"))
            rest = t[k + 2 :]
            output += self.block(rest[0].parts if rest[0] == "{}" else rest)
            output.append((row, "}"))
        return output

    def block(self, nodes):
        before = self.extra, self.guards, self.line
        code = []
        tails = []
        for t in entries(nodes):
            self.extra = []
            self.guards = []
            self.line = row = t[0].line
            if t[0] in ("for", "if", "match", "while"):
                body = self.compound(t)
            else:
                body = [(row, self.simple(t))]
            if self.guards and self.extra:
                raise Error(row, "bind propagated values before list operations", 906)
            for x in self.extra:
                code.append((row, x))
            for value, kind, v, err, earlier in self.guards:
                code.extend((row, y) for y in earlier)
                ok = "Ok" if kind == "Result" else "Some"
                code.extend([(row, "match " + value + " {"), (row, ok + "(" + v + ") => {")])
                fail = (
                    "Err(" + err + ") => return Err(" + err + ")"
                    if kind == "Result"
                    else "None => return None"
                )
                tails.append((row, "} " + fail + " }"))
            code.extend(body)
        self.extra, self.guards, self.line = before
        return code + list(reversed(tails))


# This small lexical gate leaves the native grammar, coordinates and diagnostics
# entirely untouched when no extension is present (also for malformed UTF-8).
def expand(raw):
    stripped = re.sub(r'"(?:\\.|[^"\\])*"|//[^\n]*|#[^\n]*|/\*[\s\S]*?\*/', " ", raw)
    code = raw
    origins = None
    if re.search(r"\basync\s+fn\b|\b(?:await|spawn)\s+|\byield\s*[;}\n]", stripped):
        if not (ROOT / "tools/kun_async.py").is_file():
            raise Error(1, "async fn requires Kun 0.21 or later", 910)
        from kun_async import lower_mapped

        code, origins = lower_mapped(code)
    needs = re.search(
        r"\b(?:interface|impl)\s+\w|\bfor\s+\w+\s+in\b|\?|\bFn\s*<|=\s*\[|\.\s*(?:map|filter)\s*\(\s*\w+\s*=>|\bstruct\s+[A-Z]\w*\s*\{"
        r"|(?:\blet\s+\w+\s*(?::[^=]+)?=|\breturn)\s*(?:\w+|\([^)]*\))\s*=>"
        r"|\bfn\s+\w+\s*<\s*\w+\s*:",
        stripped,
    )
    if not needs:
        for name in re.findall(r"\bfn\s+(\w+)\s*<", stripped):
            if re.search(r"\b" + re.escape(name) + r"\s*\(", stripped):
                needs = True
                break
    if needs:
        try:
            code, positions = Unit(code).emit()
        except Error as e:
            if origins and 0 < e.line <= len(origins):
                e.line = origins[e.line - 1]
            raise
        if origins:
            positions = [origins[i - 1] if 0 < i <= len(origins) else 1 for i in positions]
        origins = positions
    return code, origins


def main():
    data = sys.stdin.buffer.read(131073)
    if len(data) > 131072:
        raise Error(1, "source exceeds 131072 bytes", 601)
    try:
        source = data.decode("utf8")
    except UnicodeDecodeError:
        source = None
    code, origins = expand(source) if source is not None else (None, None)
    if "--expand" in sys.argv:
        sys.stdout.buffer.write(data if code is None else code.encode())
        return 0
    if origins is None:
        return subprocess.run([CORE], input=data, check=False).returncode
    result = subprocess.run([CORE], input=code.encode(), capture_output=True, check=False)
    original = source.split("\n")
    generated = code.split("\n")

    def point(i, j):
        if not 1 <= i <= len(origins):
            return i, j
        old = origins[i - 1]
        if not 1 <= old <= len(original):
            return i, j
        start = original[old - 1].encode()
        current = generated[i - 1].encode()
        if current == start:
            return old, j
        key = re.match(rb"[A-Za-z_0-9]+|.", current[max(0, j - 1) :])
        col = start.find(key[0]) if key else -1
        if col < 0:
            col = len(start) - len(start.lstrip())
        return old, col + 1

    def pos(m):
        i, j = point(int(m[2]), int(m[3]))
        return m[1] + b"%d:%d" % (i, j)

    def mod(m):
        i, j = point(int(m[2]), int(m[3]))
        return m[1] + b"%d %d" % (i, j)

    output = re.sub(rb"(?m)^(#)([0-9]+):([0-9]+)$", pos, result.stdout)
    output = re.sub(rb"(?m)^(@(?:import|ref) \S+ \S+ |@export \S+ )(\d+) (\d+)", mod, output)
    if not result.returncode:
        sys.stdout.buffer.write(output)
    sys.stderr.buffer.write(re.sub(rb"(?m)^(Chicken E\d+ at )(\d+):(\d+)", pos, result.stderr))
    return result.returncode


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, IndexError, TypeError, KeyError, RecursionError, AttributeError) as error:
        match = re.search(r"\bline (\d+)", str(error))
        row = getattr(error, "line", int(match[1]) if match else 1)
        number = getattr(error, "code", 900)
        detail = (
            str(error) if isinstance(error, ValueError) else "unsupported or incomplete extended syntax"
        )
        print(f"Chicken E{number:04d} at {row}:1: {detail}", file=sys.stderr)
        sys.exit(65)
