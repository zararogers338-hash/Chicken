"""Lower stackless Kun coroutines to typed Kun control-flow blocks.

A task has a program counter in async_loop.states and typed slots in the
KFC-managed frame arrays. A normal transition never schedules another task.
An await or yield commits the resume PC and returns control to the event loop.
No Python process participates in dispatch, suspension, I/O or resumption.
"""
from dataclasses import dataclass
import re


TOKEN = re.compile(
    r'(?P<space>\s+|//[^\n]*|\#[^\n]*|/\*[\s\S]*?(?:\*/|\Z))'
    r'|"(?:[^"\\\n]|\\.)*(?:"|\Z)|[A-Za-z_]\w*|\d+(?:\.\d+|[iu])?'
    r'|->|=>|==|!=|<=|>=|&&|\|\||.', re.ASCII)
ID = re.compile(r"[a-z_][a-z_0-9]{0,23}\Z")
FIELDS = dict(int="iv", uint="uv", float="fv", string="sv", bool="bv", byte="yv", ch="cv")
RESERVED = {"async", "await", "spawn", "yield", "return", "let", "if", "while",
            "else", "match", "true", "false", "none"}
NUMERIC = re.compile(r"\d+(?:\.\d+|[iu])?\Z")
KNOWN = {
    "string": {"string.trim", "string.concat", "string.from_int", "string.replace",
               "string.slice", "string.join", "freeze", "json.quote", "json.raw"},
    "bool": {"string.valid", "string.contains", "regex.fullmatch", "regex.is_match",
             "json.valid", "fs.exists", "fs.is_dir", "alive", "datetime.is_leap"},
    "float": {"math.abs", "math.sqrt", "math.sin", "math.cos", "math.pi", "math.exp"},
    "ch": {"hen", "cock", "basket", "hatch"},
    "uint": {"read", "readn", "writen", "open", "close"},
}
POLL = {"async.readable": 0, "async.writable": 1}


@dataclass
class Function:
    name: str
    start: int
    body: int
    end: int
    args: list
    result: str
    kind: int


@dataclass
class Local:
    kind: str
    slot: int
    # None denotes an ordinary variable, "" denotes a task returning void.
    job: str | None = None

    def access(self):
        return f"__kaq.{FIELDS[self.kind]}[__kabase + {self.slot}]"


class Source:
    def __init__(self, text):
        self.text = text
        self.tokens, self.lines, self.begin, self.end = [], [], [], []
        line = 1
        for match in TOKEN.finditer(text):
            value = match[0]
            if not match.lastgroup:
                self.tokens.append(value)
                self.lines.append(line)
                self.begin.append(match.start())
                self.end.append(match.end())
            elif value.startswith("/*") and not value.endswith("*/"):
                raise ValueError(f"line {line}: unterminated comment")
            line += value.count("\n")
        self.n = len(self.tokens)
        self.tokens.extend([""]*5)
        self.lines.extend([line]*5)
        self.mate = {}
        stack = []
        for i in range(self.n):
            t = self.tokens[i]
            if t in ("(", "[", "{"):
                stack.append(i)
            elif t in (")", "]", "}"):
                if not stack or self.tokens[stack[-1]] + t not in ("()", "[]", "{}"):
                    self.fail(i, "unmatched closing delimiter")
                j = stack.pop()
                self.mate[i] = j
                self.mate[j] = i
        if stack:
            self.fail(stack[-1], "unclosed delimiter")
        self.jobs = {}
        self.results = {}
        self.imported = False

    def fail(self, i, why):
        raise ValueError(f"line {self.lines[min(i,self.n)]}: async: {why}")

    def top(self, a, b):
        """Token indices, skipping balanced subexpressions."""
        while a < b:
            yield a
            a = self.mate[a]+1 if self.tokens[a] in ("(", "[", "{") else a+1

    def declarations(self):
        t = self.tokens
        for i in self.top(0, self.n):
            if t[i:i+4] == ["import", "std", ".", "async"]:
                self.imported = True
            if t[i] != "fn" or t[i+2] != "(":
                continue
            fn = t[i+1]
            after = self.mate[i+2]+1
            result = t[after+1] if t[after] == "->" else ""
            self.results[fn] = result
            if result:
                after += 2
            marked = i > 0 and t[i-1] == "async"
            if not marked and (fn != "main" or t[after] != "{" or not any(
                    x in ("await", "spawn", "yield") for x in t[after:self.mate[after]])):
                continue
            start = i-int(marked)
            if start and t[start-1] in ("pub", "export"):
                self.fail(start-1, "coroutines are local to one compilation unit")
            if not ID.fullmatch(fn) or fn in RESERVED or fn in self.jobs:
                self.fail(i+1, "invalid or duplicate coroutine name")
            if t[after] != "{" or (result and result not in FIELDS):
                self.fail(after, "use a scalar result or omit the result type")
            args = []
            j = i+3
            while j < self.mate[i+2]:
                if not ID.fullmatch(t[j]) or t[j+1] != ":" or t[j+2] not in FIELDS:
                    self.fail(j, "expected a named scalar parameter")
                args.append((t[j], t[j+2]))
                j += 3
                if j < self.mate[i+2]:
                    if t[j] != ",":
                        self.fail(j, "expected a comma between parameters")
                    j += 1
            if fn == "main" and (args or result):
                self.fail(i+1, "main takes no arguments and returns no value")
            self.jobs[fn] = Function(fn, start, after, self.mate[after], args, result,
                                     len(self.jobs)+1)
        if self.jobs:
            for i in range(self.n):
                if t[i].startswith("__ka"):
                    self.fail(i, "the __ka prefix is reserved in coroutine programs")
            if "main" not in self.jobs:
                self.fail(next(iter(self.jobs.values())).start, "use async fn main() as entry point")
        return self.jobs


class Lower:
    def __init__(self, source, fn):
        self.src, self.fn = source, fn
        self.t = source.tokens
        self.states, self.used = [[]], set()
        self.args = {}
        for name, kind in fn.args:
            self.bind(self.args, name, kind, fn.start)

    def bind(self, env, name, kind, loc, job=None):
        if (not ID.fullmatch(name) or name in RESERVED or name in self.used
                or name in FIELDS or kind not in FIELDS):
            self.src.fail(loc, "expected a fresh variable with a scalar type")
        self.used.add(name)
        if len(self.used) >= 64:
            self.src.fail(loc, "more than 63 arguments and locals")
        env[name] = Local(kind, len(self.used), job)
        return env[name].access()

    def create(self):
        self.states.append([])
        return len(self.states)-1

    def emit(self, state, line, code):
        self.states[state].append((self.src.lines[line], code))

    def jump(self, state, line, dest, suspend=False):
        self.emit(state, line, f"__kaq.states[__kai] = {dest}")
        self.emit(state, line, "return 0" if suspend else "return 1")

    def expr(self, a, b, env):
        if a == b:
            self.src.fail(a, "empty expression")
        words = []
        for i in range(a, b):
            name = self.t[i]
            member = i > a and self.t[i-1] == "."
            if not member and name in env:
                if env[name].job is not None:
                    self.src.fail(i, "a task handle may only be used after await")
                name = env[name].access()
            elif not member and name in ("spawn", "await", "yield"):
                self.src.fail(i, "put the suspension or spawn in a separate statement")
            elif not member and name in self.src.jobs and i+1 < b and self.t[i+1] == "(":
                self.src.fail(i, "use spawn or await to start an async function")
            words.append(name)
        return " ".join(words)

    def infer(self, a, b, env):
        t = self.t
        while a < b and t[a] == "(" and self.src.mate[a] == b-1:
            a, b = a+1, b-1
        if a >= b:
            self.src.fail(a, "missing initializer")
        if any(t[i] in ("==", "!=", "<", ">", "<=", ">=", "&&", "||")
               for i in self.src.top(a, b)):
            return "bool"
        first = t[a+1] if t[a] == "-" else t[a]
        if first in env:
            return env[first].kind
        if first in ("true", "false", "!"):
            return "bool"
        if first in FIELDS:
            return first
        if first.startswith('"'):
            return "string"
        if first == "none":
            return "ch"
        if NUMERIC.fullmatch(first):
            return "uint" if first.endswith("u") else "float" if "." in first else "int"
        name = first if t[a+1] != "." else first+"."+t[a+2]
        for kind, choices in KNOWN.items():
            if name in choices:
                return kind
        if first in ("array", "new", "List", "Map"):
            self.src.fail(a, "keep records and containers in a synchronous helper")
        return self.src.results.get(name, "int")

    def call(self, a, b, env):
        if a >= b:
            self.src.fail(a, "expected a task or function call")
        t = self.t
        paren = a+3 if t[a+1] == "." else a+1
        if paren >= b or t[paren] != "(" or self.src.mate[paren] != b-1:
            self.src.fail(a, "expected one complete coroutine call")
        name = "".join(t[a:paren])
        args = []
        i = paren+1
        for j in self.src.top(i, b-1):
            if t[j] == ",":
                args.append(self.expr(i, j, env))
                i = j+1
        if i < b-1:
            args.append(self.expr(i, b-1, env))
        return name, args

    def spawn(self, name, args, at):
        job = self.src.jobs.get(name)
        if not job or name == "main":
            self.src.fail(at, f"unknown async function {name}")
        if len(args) != len(job.args):
            self.src.fail(at, f"{name} expects {len(job.args)} argument(s)")
        return f"__kaspawn{job.kind}(__kaq" + "".join(", "+arg for arg in args) + ")", job.result

    def suspend(self, state, i, a, b, env):
        # Each operand is evaluated once before yielding. A join keeps its
        # target in parents[] so resumption never replays a side effect.
        value, kind = "", ""
        if b == a+1 and self.t[a] in env and env[self.t[a]].job is not None:
            handle = env[self.t[a]]
            target, kind = handle.access(), handle.job
        else:
            name, args = self.call(a, b, env)
            if name in ("async.sleep_ms", "os.sleep_ms", "sleep_ms"):
                if len(args) != 1:
                    self.src.fail(a, "sleep_ms takes one duration in milliseconds")
                self.emit(state, i, f"async_delay(__kaq, __kai, {args[0]})")
                target = ""
            elif name in POLL:
                if len(args) != 2:
                    self.src.fail(a, "readiness takes a descriptor and timeout in milliseconds")
                self.emit(state, i, f"async_watch(__kaq, __kai, {args[0]}, {args[1]}, {POLL[name]})")
                target = ""
                value, kind = "__kaq.status[__kai]", "int"
            else:
                target, kind = self.spawn(name, args, a)
        if target:
            self.emit(state, i, f"async_join(__kaq, __kai, {target})")
            if kind:
                value = f"__kaq.{FIELDS[kind]}[__kaq.parents[__kai] * __kaq.width]"
        resumed = self.create()
        self.jump(state, i, resumed, True)
        return resumed, value, kind

    def statement(self, i, b, state, env):
        t = self.t
        if t[i] == "yield":
            if i+1 != b:
                self.src.fail(i, "yield takes no value")
            resumed = self.create()
            self.jump(state, i, resumed, True)
            return resumed
        declare, returning = t[i] == "let", t[i] == "return"
        name, annotation = "", ""
        a = i+1 if returning else i
        if declare:
            name = t[i+1]
            a = i+2
            if t[a] == ":":
                annotation = t[a+1]
                if annotation not in FIELDS:
                    self.src.fail(a, "use an explicit scalar type")
                a += 2
            if a >= b or t[a] != "=":
                self.src.fail(i, "expected a let initializer")
            a += 1
        elif i+1 < b and t[i+1] == "=":
            name = t[i]
            if name not in env or env[name].job is not None:
                self.src.fail(i, "expected a previously initialized scalar variable")
            a = i+2
        if a < b and t[a] == "spawn":
            value, result = self.spawn(*self.call(a+1, b, env), a)
            if returning or (name and not declare) or annotation:
                self.src.fail(a, "bind a task handle with let name = spawn worker(...)")
            if declare:
                value = self.bind(env, name, "int", i, result)+" = "+value
            self.emit(state, i, value)
            return state
        if a < b and t[a] == "await":
            state, value, kind = self.suspend(state, i, a+1, b, env)
            if not name and not returning:
                return state
        else:
            value = self.expr(a, b, env) if a < b else ""
            kind = self.infer(a, b, env) if declare and not annotation else ""
        if returning:
            if bool(value) != bool(self.fn.result):
                self.src.fail(i, "return value does not match the async function signature")
            if value:
                self.emit(state, i, f"__kaq.{FIELDS[self.fn.result]}[__kabase] = {value}")
            self.emit(state, i, "return -1")
            return None
        if not value:
            self.src.fail(i, "missing value or await of a void operation")
        if name:
            dest = self.bind(env, name, annotation or kind, i) if declare else env[name].access()
            value = dest+" = "+value
        self.emit(state, i, value)
        return state

    def branch(self, i, end, state, env):
        t = self.t
        opening = next((j for j in self.src.top(i+1, end) if t[j] == "{"), end)
        if opening == end:
            self.src.fail(i, "missing block after condition")
        cond = self.expr(i+1, opening, env)
        loop = t[i] == "while"
        if loop:
            test = self.create()
            self.jump(state, i, test)
            state = test
        yes, no = self.create(), self.create()
        self.emit(state, i, "if "+cond+" {")
        self.emit(state, i, f"    __kaq.states[__kai] = {yes}")
        self.emit(state, i, "} else {")
        self.emit(state, i, f"    __kaq.states[__kai] = {no}")
        self.emit(state, i, "}")
        self.emit(state, i, "return 1")
        last = self.src.mate[opening]
        left = self.block(opening+1, last, yes, dict(env))
        j = last+1
        if loop:
            if left is not None:
                self.jump(left, last, state)
            return j, no
        right = no
        if j < end and t[j] == "else":
            j += 1
            if t[j] == "if":
                j, right = self.branch(j, end, no, dict(env))
            elif t[j] == "{":
                right = self.block(j+1, self.src.mate[j], no, dict(env))
                j = self.src.mate[j]+1
            else:
                self.src.fail(j, "expected if or a block after else")
        if left is None or right is None:
            return j, left if right is None else right
        dest = self.create()
        self.jump(left, last, dest)
        self.jump(right, j-1, dest)
        return j, dest

    def block(self, i, end, state, env):
        t = self.t
        while i < end:
            if t[i] == ";":
                i += 1
                continue
            if state is None:
                self.src.fail(i, "unreachable statement after return")
            if t[i] in ("if", "while"):
                i, state = self.branch(i, end, state, env)
                continue
            if t[i] == "match":
                opening = next((j for j in self.src.top(i+1, end) if t[j] == "{"), end)
                if opening == end:
                    self.src.fail(i, "missing match block")
                close = self.src.mate[opening]
                if any(w in ("await", "spawn", "yield", "return", "let") for w in t[opening:close]):
                    self.src.fail(i, "put complex match arms in a synchronous helper")
                if any(t[j] in env and t[j+1:j+3] == [")", "=>"] for j in range(opening, close)):
                    self.src.fail(i, "match binding hides a coroutine local")
                # Keep newlines between arms, which need not be comma-separated.
                start = i
                for j in range(i+1, close+2):
                    if j == close+1 or self.src.lines[j] != self.src.lines[start]:
                        self.emit(state, start, self.expr(start, j, env))
                        start = j
                i = close+1
                continue
            j = next((k for k in self.src.top(i,end) if t[k] == ";" or
                      (k > i and self.src.lines[k] > self.src.lines[k-1])), end)
            state = self.statement(i, j, state, env)
            i = j
        return state

    def compile(self):
        fn = self.fn
        last = self.block(fn.body+1, fn.end, 0, dict(self.args))
        if last is not None:
            if fn.result:
                self.src.fail(fn.start, "each path must return a value")
            self.emit(last, fn.end, "return -1")
        head = self.src.lines[fn.start]
        tail = self.src.lines[fn.end]
        args = "".join(f", {name}: {typ}" for name, typ in fn.args)
        lines = [(head, f"fn __kaspawn{fn.kind}(__kaq: async_loop{args}) -> int {{"),
                 (head, f"    let __kai = async_ticket(__kaq, {fn.kind})"),
                 (head, "    let __kabase = __kai * __kaq.width")]
        for name, arg in self.args.items():
            lines.append((head, f"    {arg.access()} = {name}"))
        lines += [(head,"    return __kai"), (head,"}"),
                  (head,f"fn __kastep{fn.kind}(__kaq: async_loop, __kai: int) -> int {{"),
                  (head,"    let __kabase = __kai * __kaq.width")]
        for n, state in enumerate(self.states):
            lines.append((state[0][0],f"    if __kaq.states[__kai] == {n} {{"))
            lines.extend((line, "        "+code) for line, code in state)
            lines.append((state[-1][0],"    }"))
        lines += [(tail,'    println("async: invalid program counter")'),
                  (tail,"    exit(70)"),(tail,"    return -1"),(tail,"}")]
        return lines


def driver(jobs, width):
    lines = ["fn __kadrive(__kaq: async_loop, __kai: int) -> int {"]
    for job in jobs.values():
        lines.append(f"    if __kaq.kinds[__kai] == {job.kind} {{ return __kastep{job.kind}(__kaq, __kai) }}")
    lines.extend(["    exit(70)", "    return -1", "}", "fn main() {",
                  f"    let __kaq = async_new({width})",
                  f"    __kaspawn{jobs['main'].kind}(__kaq)",
                  "    while __kaq.live > 0 {",
                  "        let __kai = async_next(__kaq)",
                  "        let __karc = __kadrive(__kaq, __kai)",
                  "        while __karc == 1 { __karc = __kadrive(__kaq, __kai) }",
                  "        if __karc < 0 { async_finish(__kaq, __kai) }",
                  "    }", "}"])
    return lines


def lower_mapped(text: str) -> tuple[str, list[int]]:
    """Return ordinary Kun plus one 1-based input line per emitted line."""
    if not re.search(r"\b(?:async|await|spawn|yield)\b", text):
        return text, list(range(1,len(text.splitlines())+1))
    source = Source(text)
    jobs = source.declarations()
    if not jobs:
        return text, list(range(1,len(text.splitlines())+1))
    output, mapping = [], []

    def original(a, b, line):
        segment = text[a:b]
        if not segment:
            return
        breaks = segment.count("\n")
        for k, value in enumerate(segment.split("\n")):
            if value or k < breaks:
                output.append(value)
                mapping.append(line+k)

    def write(pairs):
        for number, value in pairs:
            output.append(value)
            mapping.append(number)

    if not source.imported:
        write([(1, "import std.async")])
    start, start_line, width = 0, 1, 1
    try:
        for fn in jobs.values():
            original(start, source.begin[fn.start], start_line)
            lowerer = Lower(source, fn)
            write(lowerer.compile())
            width = max(width, len(lowerer.used)+1)
            start, start_line = source.end[fn.end], source.lines[fn.end]
    except RecursionError:
        raise ValueError("line 1: async: control flow nesting too deep") from None
    original(start, len(text), start_line)
    write((source.lines[jobs["main"].start], line) for line in driver(jobs,width))
    return "\n".join(output)+"\n", mapping


def lower(text: str) -> str:
    return lower_mapped(text)[0]
