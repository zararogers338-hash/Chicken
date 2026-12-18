"""Equivalence of a bounded, pure fragment of Kun, with checked int64 arithmetic.

No compiler command, package import, generated Python or external solver is
executed when checking an expression. Only established proofs return PROVED.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import itertools
import json
from math import gcd, prod
import re
import sys


MIN_INT = -(1 << 63)
MAX_INT = (1 << 63) - 1
_SWAP = {"<": ">", ">": "<", "<=": ">=", ">=": "<=", "==": "==", "!=": "!="}
_NOT = {"<": ">=", ">": "<=", "<=": ">", ">=": "<", "==": "!=", "!=": "=="}


def normalize_compare(op, swapped=False, negated=False):
    """Normalize the relation only. Do not reorder effectful operand evaluation."""
    if op not in _SWAP:
        raise ValueError("unsupported comparison")
    if swapped:
        op = _SWAP[op]
    return _NOT[op] if negated else op


def exclusive_bound(op, value, swapped=False, negated=False):
    """Return U for the equivalent signed predicate x < U if representable."""
    if type(value) is not int or not MIN_INT <= value <= MAX_INT or op not in _SWAP:
        return None
    op = normalize_compare(op, swapped, negated)
    if op == "<":
        return value
    if op == "<=" and value < MAX_INT:
        return value + 1
    return None


_PREC = {"||": 1, "&&": 2, "==": 3, "!=": 3, "<": 4, ">": 4,
         "<=": 4, ">=": 4, "+": 5, "-": 5, "*": 6, "/": 6, "%": 6}
_TOKEN = re.compile(r"\s+|[0-9]+i?|[A-Za-z_][A-Za-z_0-9]*|<=|>=|==|!=|&&|\|\||[-+*/%<>()!]")
_NAME = r"[A-Za-z_][A-Za-z_0-9]*"
_MAX_TOKENS, _MAX_VARS = 192, 12


class ParseError(ValueError):
    pass


def parse(text):
    """Return (tree, type). Precedence and operand order follow kun-parser.chh."""
    if not isinstance(text, str) or not 1 <= len(text) <= 4096:
        raise ParseError("表达式长度应在 1 到 4096 之间")
    words = []
    pos = 0
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m:
            raise ParseError(f"第 {pos+1} 个字符无法识别")
        pos = m.end()
        if not m[0].isspace():
            words.append(m[0])
    if not words or len(words) > _MAX_TOKENS:
        raise ParseError(f"表达式须含 1 到 {_MAX_TOKENS} 个词法单元")
    words.append("")
    cur = 0

    def take():
        nonlocal cur
        token = words[cur]
        if not token:
            raise ParseError("表达式不完整")
        cur += 1
        return token

    def accept_type(kind, wanted, token):
        if kind != wanted:
            raise ParseError(f"{token} 需要 {wanted} 操作数")

    def expr(priority=1):
        token = take()
        if token == "(":
            x, ty = expr()
            if take() != ")":
                raise ParseError("缺少右括号")
        elif token[0].isdigit() or token == "-" and words[cur][:1].isdigit():
            n = take() if token == "-" else token
            signed = n.endswith("i")
            n = n.removesuffix("i").lstrip("0") or "0"
            if len(n) > 19:
                raise ParseError("整数常量过长")
            n = int(n) * (-1 if token == "-" else 1)
            if not signed and n > 4294967295:
                raise ParseError("E0301 正整数超过 4294967295，须加 i 后缀")
            if not MIN_INT <= n <= MAX_INT:
                raise ParseError("常量超出 int64 范围")
            x, ty = ("num", n), "int"
        elif token in ("!", "-"):
            x, ty = expr(7)
            accept_type(ty, "bool" if token == "!" else "int", token)
            x = ("!", x) if token == "!" else ("-", ("num", 0), x)
        elif token in ("true", "false"):
            x, ty = ("bool", token == "true"), "bool"
        elif token == "len" and words[cur] == "(":
            take()
            name = take()
            if not re.fullmatch(_NAME, name) or take() != ")" or name in ("true", "false"):
                raise ParseError("len 仅支持一个数组名")
            x, ty = ("var", f"len({name})"), "int"
        elif re.fullmatch(_NAME, token):
            x, ty = ("var", token), "int"
        else:
            raise ParseError(f"意外的符号 {token}")
        while _PREC.get(words[cur], 0) >= priority:
            op = take()
            y, right = expr(_PREC[op] + 1)
            if op in ("&&", "||"):
                accept_type(ty, "bool", op)
            elif op not in ("==", "!="):
                accept_type(ty, "int", op)
            accept_type(right, ty, op)
            ty = "bool" if op in _SWAP or op in ("&&", "||") else "int"
            # Kun evaluates the right operand first for > and <=. Translate
            # those to the actual operand order before checking any faults.
            if op in (">", "<="):
                x = (normalize_compare(op, swapped=True), y, x)
            else:
                x = (op, x, y)
        return x, ty

    answer = expr()
    if words[cur]:
        raise ParseError(f"不支持的调用或多余符号 {words[cur]}")
    return answer


class Fault(Exception):
    pass


def quotient(a, b):
    q = abs(a) // abs(b)
    return -q if (a < 0) != (b < 0) else q


def concrete(node, values):
    op, arg = node[:2]
    if op in ("num", "bool"):
        return arg
    if op == "var":
        return values[arg]
    a = concrete(arg, values)
    if op == "!":
        return not a
    if op == "&&":
        return a and concrete(node[2], values)
    if op == "||":
        return a or concrete(node[2], values)
    b = concrete(node[2], values)
    if op == "<":
        return a < b
    if op == ">=":
        return a >= b
    if op == "==":
        return a == b
    if op == "!=":
        return a != b
    if op in ("/", "%"):
        if b == 0:
            raise Fault("E0303" if op == "/" else "E0304")
        if a == MIN_INT and b == -1:
            raise Fault("E0313")
        q = quotient(a, b)
        return q if op == "/" else a - q*b
    result = a+b if op == "+" else a-b if op == "-" else a*b
    if not MIN_INT <= result <= MAX_INT:
        raise Fault("E0313")
    return result


def observed(node, values):
    try:
        return concrete(node, values)
    except Fault as err:
        return str(err)


class Budget(Exception):
    """The proof is inconclusive if a normalization exceeds its resource cap."""


# Integer values have a sparse polynomial key. Each monomial is a sorted
# tuple of variable names / interned opaque values, followed by a coefficient.
def poly(terms):
    return tuple(sorted((m, c) for m, c in terms.items() if c))


def const(n):
    return (((), n),) if n else ()


def combine(op, x, y):
    result = {}
    if op == "*":
        if len(x)*len(y) > 1024:
            raise Budget()
        for a, m in x:
            for b, n in y:
                key = tuple(sorted(a+b))
                result[key] = result.get(key, 0) + m*n
    else:
        result.update(x)
        for b, n in y:
            result[b] = result.get(b, 0) + (n if op == "+" else -n)
    if len(result) > 128:
        raise Budget()
    return poly(result)


def predicate(form, equal):
    """Test form == 0 or form <= 0 using mathematical integers only."""
    terms = dict(form)
    c = terms.pop((), 0)
    if not terms:
        return c == 0 if equal else c <= 0
    divisor = gcd(*terms.values())
    if equal and c % divisor:
        return False
    if equal:
        # Equality is the intersection of the two opposite closed cuts.
        # Sharing cuts with inequalities also proves trichotomy.
        return ("&&", predicate(form, False),
                predicate(tuple((m, -n) for m, n in form), False))
    sign = -1 if min(terms.items())[1] < 0 else 1
    terms = {m: sign*n//divisor for m, n in terms.items()}
    # Normalize a <= b into a canonical integer cut. A negative leading
    # coefficient reverses the relation: -z+c <= 0 iff !(z+1-c <= 0).
    c = -(-c//divisor)
    key = ("le", poly(terms), c if sign > 0 else 1-c)
    return key if sign > 0 else ("!", key)


def negate(key):
    if type(key) is bool:
        return not key
    return key[1] if key[0] == "!" else ("!", key)


def truth_table(x, y):
    """Model Boolean connectives using an over-approximation of feasible cuts."""
    variables = {}

    def walk(key):
        if type(key) is bool:
            return -1 if key else 0
        op = key[0]
        if op == "!":
            return ~walk(key[1])
        if op in ("&&", "||", "==", "!="):
            a, b = walk(key[1]), walk(key[2])
            return {"&&": a & b, "||": a | b, "!=": a ^ b, "==": ~(a ^ b)}[op]
        if key not in variables:
            i = len(variables)
            if i >= 12:
                raise Budget()
            group = 1 << i
            variables[key] = (((1 << 4096)-1) // ((1 << group)+1))
        return variables[key]

    diff = (walk(x) ^ walk(y)) & ((1 << 4096)-1)
    # Distinct polynomials are unrelated. For the same polynomial P,
    # P+c <= 0 implies P+d <= 0 whenever c > d. Exclude only assignments
    # that violate these implications, never an actual integer input.
    for (_, p, c), strict in variables.items():
        for (_, q, d), loose in variables.items():
            if p == q and c > d:
                diff &= ~strict | loose
    return diff == 0

@dataclass(frozen=True)
class Value:
    key: object
    safe: bool
    kind: str = "int"
    lo: int = MIN_INT
    hi: int = MAX_INT
    # A truncating quotient times its denominator lies between zero and
    # the original numerator. This improves naïve interval multiplication.
    quotient_of: tuple | None = None


def boolean(k):
    return Value(k, True, "bool")


def number(n):
    return Value(const(n), True, "int", n, n)


def bounds(x, y):
    a, b = x
    c, d = y
    endpoints = a*c, a*d, b*c, b*d
    return min(endpoints), max(endpoints)


class Domain:
    def __init__(self, ranges):
        self.ranges = ranges.copy()
        self.atoms = {}

    def analyze(self, node):
        op, arg = node[:2]
        if op == "num":
            return number(arg)
        if op == "var":
            lo, hi = self.ranges[arg]
            return number(lo) if lo == hi else Value((((arg,), 1),), True, "int", lo, hi)
        if op == "bool":
            return boolean(arg)
        a = self.analyze(arg)
        if op == "!":
            return Value(negate(a.key), a.safe, "bool")
        if a.safe and op in ("&&", "||") and type(a.key) is bool:
            # The right side may contain a fault hidden by a constant short circuit.
            if a.key == (op == "||"):
                return a
            return self.analyze(node[2])
        b = self.analyze(node[2])
        result_kind = "bool" if op in _SWAP or op in ("&&", "||") else "int"
        # Unsafe subtrees are opaque and ordered. Never drop a fault by
        # multiplying by zero, or change the order of independent faults.
        opaque = Value(("ordered", op, a.key, b.key), False, result_kind)
        if not (a.safe and b.safe):
            return opaque
        if a.kind == "bool":
            return boolean((op, a.key, b.key))
        if op in _SWAP:
            if op in ("==", "!="):
                eq = False if a.hi < b.lo or b.hi < a.lo else predicate(
                    combine("-", a.key, b.key), True)
                return boolean(eq if op == "==" else negate(eq))
            # Use the same exclusive-bound rule as the native loop pass.
            # Kun has already swapped the operands of x <= limit.
            if op == ">=" and a.lo == a.hi:
                limit = exclusive_bound(op, a.lo, swapped=True)
                if limit is not None:
                    op, a, b = "<", b, number(limit)
            if a.hi < b.lo:
                key = True
            elif a.lo >= b.hi:
                key = False
            else:
                diff = combine("-", a.key, b.key)
                key = predicate(combine("+", diff, const(1)), False)
            return boolean(key if op == "<" else negate(key))
        if op in ("/", "%"):
            if (b.lo <= 0 <= b.hi) or (a.lo == MIN_INT and b.lo <= -1 <= b.hi):
                return opaque
            vs = [quotient(x, y) for x in (a.lo, a.hi) for y in (b.lo, b.hi)]
            lo, hi = min(vs), max(vs)
            if lo == hi:
                q = const(lo)
            elif b.lo == b.hi == 1 or not a.key:
                q = a.key
            elif b.lo == b.hi == -1:
                q = combine("-", (), a.key)
            elif a.key == b.key:
                q = const(1)
            elif b.lo == b.hi and all(c % b.lo == 0 for _,c in a.key):
                q = tuple((m, c//b.lo) for m,c in a.key)
            else:
                name = self.atoms.setdefault((a.key, b.key), f"#{len(self.atoms)}")
                self.ranges[name] = lo, hi
                q = (((name,), 1),)
            if op == "/":
                return Value(q, True, "int", lo, hi, (b.key, a.lo, a.hi))
            radius = max(abs(b.lo), abs(b.hi))-1
            lo, hi = max(-radius, min(0,a.lo)), min(radius,max(0,a.hi))
            key = combine("-", a.key, combine("*", q, b.key))
            return Value(key, True, "int", lo, hi)

        key = combine(op, a.key, b.key)
        if op == "+":
            lo, hi = a.lo+b.lo, a.hi+b.hi
        elif op == "-":
            lo, hi = a.lo-b.hi, a.hi-b.lo
        else:
            lo, hi = bounds((a.lo, a.hi), (b.lo, b.hi))
            for u,v in ((a,b),(b,a)):
                if u.quotient_of and u.quotient_of[0] == v.key:
                    _, left, right = u.quotient_of
                    lo, hi = max(lo,min(0,left)), min(hi,max(0,right))
        # The polynomial uses arbitrary precision only for a mathematical
        # bound. The subtree itself must still be safe in the source order.
        if lo < MIN_INT or hi > MAX_INT:
            low = high = 0
            for factors, coefficient in key:
                interval = coefficient, coefficient
                for name in factors:
                    interval = bounds(interval, self.ranges[name])
                low += interval[0]
                high += interval[1]
            lo, hi = max(lo,low), min(hi,high)
        if MIN_INT <= lo <= hi <= MAX_INT:
            return number(lo) if lo == hi else Value(key, True, "int", lo, hi)
        if op in ("+", "*"):
            return Value(("checked", op, frozenset((a.key,b.key))), False)
        return opaque


def symbolic(x, y, ranges):
    context = Domain(ranges)
    a,b = context.analyze(x), context.analyze(y)
    if a.safe != b.safe:
        return False
    if a.key == b.key:
        return True
    return a.safe and a.kind == "bool" and truth_table(a.key, b.key)


def mentions(node):
    if node[0] in ("num", "var"):
        yield node
    else:
        for arg in node[1:]:
            if isinstance(arg, tuple):
                yield from mentions(arg)


def split_ranges(ranges):
    chunks = {}
    for n,(lo,hi) in ranges.items():
        bounds = [lo] + [i for i in (MIN_INT+1,-1,0,1) if lo < i <= hi] + [hi+1]
        chunks[n] = [(p,q-1) for p,q in zip(bounds,bounds[1:])]
    if not 1 < prod(map(len,chunks.values())) <= 64:
        return
    for box in itertools.product(*chunks.values()):
        yield dict(zip(chunks,box))


def sample(ranges, constants):
    # Samples can only disprove. They never count as a proof over a larger box.
    def points(lo,hi):
        candidates = [lo,hi,0,-1,1,lo+1,hi-1,(lo+hi)//2,2,-2,3037000500,-3037000500]
        candidates += [v for c in sorted(constants) for v in (c,c-1,c+1,-c)]
        return list(dict.fromkeys(x for x in candidates if lo <= x <= hi))[:64]
    pts = {k:points(*v) for k,v in ranges.items()}
    for j in (0,1,2):
        base = {k:p[j % len(p)] for k,p in pts.items()}
        yield base
        for k,p in pts.items():
            for n in p:
                yield {**base,k:n}
    for t in itertools.islice(itertools.product(*pts.values()),512):
        yield dict(zip(pts,t))


def prove(left, right, ranges=None):
    x,tx = parse(left)
    y,ty = parse(right)
    if tx != ty:
        raise ParseError("两边的结果类型不同")
    terms = list(mentions(x))+list(mentions(y))
    names = sorted({v for k,v in terms if k=="var"})
    if len(names)>_MAX_VARS:
        raise ParseError(f"最多 {_MAX_VARS} 个变量")
    box = {n: (0 if n.startswith("len(") else MIN_INT, MAX_INT) for n in names}
    for key,limits in (ranges or {}).items():
        if key not in box:
            raise ParseError(f"未使用的范围变量 {key}")
        if (not isinstance(limits,(tuple,list)) or len(limits)!=2
                or any(type(n) is not int for n in limits)
                or not box[key][0] <= limits[0] <= limits[1] <= MAX_INT):
            raise ParseError(f"{key} 的范围无效")
        box[key] = tuple(limits)
    def result(status, reason, **extra):
        return dict(status=status, reason=reason, ranges=box, **extra)

    if x == y:
        return result("PROVED", "两式具有相同的类型、求值顺序和计算结构")
    try:
        if symbolic(x,y,box):
            return result("PROVED", "受检算术、比较或布尔规范式一致")
    except Budget:
        pass
    exhaustive = prod(hi-lo+1 for lo,hi in box.values()) <= 4096
    if exhaustive:
        inputs = (dict(zip(names,p)) for p in itertools.product(
            *(range(lo,hi+1) for lo,hi in box.values())))
    else:
        inputs = sample(box,{v for k,v in terms if k=="num"})
    count = 0
    for values in inputs:
        count += 1
        a,b = observed(x,values),observed(y,values)
        if a != b:
            return result("COUNTEREXAMPLE","相同输入产生不同值或不同算术错误",
                          witness=values, left=a, right=b)
    if exhaustive:
        return result("PROVED",f"穷举了指定范围内全部 {count} 组输入")
    try:
        parts = list(split_ranges(box))
        if parts and all(symbolic(x,y,p) for p in parts):
            return result("PROVED",f"全部 {len(parts)} 个互补区间均通过符号证明")
    except Budget:
        pass
    return result("UNKNOWN","尚无证明，边界抽查未找到反例")


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(64, f"kun equiv: {message}\n")


def main():
    parser = Parser(prog="kun equiv", allow_abbrev=False,
                    description="Check pure int64 and Boolean expressions, including arithmetic errors.")
    parser.add_argument("left", metavar="LEFT")
    parser.add_argument("right", metavar="RIGHT")
    parser.add_argument("--range", action="append", metavar="NAME=LO..HI",
                        default=[], help="inclusive int64 interval, repeatable")
    parser.add_argument("--json", action="store_true")
    opts = parser.parse_args()
    try:
        ranges = {}
        for spec in opts.range:
            match = re.fullmatch(rf"({_NAME}|len\({_NAME}\))=(-?[0-9]{{1,19}})(?:\.\.|:)(-?[0-9]{{1,19}})",spec)
            if not match or match[1] in ranges:
                raise ParseError("无效或重复的 --range 参数")
            ranges[match[1]]=int(match[2]),int(match[3])
        r = prove(opts.left,opts.right,ranges)
    except ParseError as err:
        parser.error(str(err))
    if opts.json:
        print(json.dumps(r,ensure_ascii=False,sort_keys=True))
    else:
        print(r["status"], "·", r["reason"])
        if opts.range:
            print("范围", "  ".join(opts.range))
        if "witness" in r:
            print("输入", ", ".join(f"{k}={v}" for k,v in r["witness"].items()) or "无变量")
            print("左式", r["left"], "  右式", r["right"])
    return {"PROVED":0, "COUNTEREXAMPLE":1, "UNKNOWN":2}[r["status"]]


if __name__=="__main__":
    sys.exit(main())
