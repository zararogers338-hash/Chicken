"""Typed SSA facts for a validated, straight-line CHV1 loop body.

An operation defines how to interpret its input bits. A local can hold a new
type at its next definition. Header phis join unknown first-iteration bits
with a backedge definition, never with a guessed initializer.
"""
from __future__ import annotations

from dataclasses import dataclass
from kun_ir import induction

MASK = (1 << 64) - 1
MIN = -(1 << 63)
MAX = (1 << 63) - 1
SIGNED = (MIN, MAX)
UNSIGNED = (0, MASK)
BOOL = (0, 1)

_SIGNATURES = {
    **{op: ("u64", "u64") for op in (21, 22, 23, 24, 25, 61)},
    **{op: ("i64", "i64") for op in (62, 63, 64, 65, 66)},
    **{op: ("f64", "f64") for op in (69, 70, 71, 72)},
    26: ("bits", "bool"), 27: ("u64", "bool"), 67: ("i64", "bool"),
    73: ("f64", "bool"), 74: ("f64", "bool"), 76: ("i64", "f64"),
}


def classify(opcode):
    """Return (operand interpretation, result kind), or None for an unknown op."""
    return _SIGNATURES.get(opcode)


def signed_range(opcode, left, right):
    """Signed result iff the entire operation is proven free of overflow."""
    if left is None or right is None:
        return
    a, b = left
    c, d = right
    if opcode == 62:
        low, high = a + c, b + d
    elif opcode == 63:
        low, high = a - d, b - c
    elif opcode == 64:
        products = (a*c, a*d, b*c, b*d)
        low, high = min(products), max(products)
    else:
        return
    if MIN <= low <= high <= MAX:
        return low, high


@dataclass(frozen=True, slots=True)
class Value:
    number: int
    kind: str
    interval: tuple[int, int] | None

    def view(self, kind):
        """Reinterpret a word without truncating or crossing a sign discontinuity."""
        if kind == "bits":
            kind = "u64"
        if self.interval is None:
            return SIGNED if kind == "i64" else UNSIGNED
        lo, hi = self.interval
        if kind == "i64" and hi > MAX:
            return (lo - MASK - 1, hi - MASK - 1) if lo > MAX else SIGNED
        if kind == "u64" and lo < 0:
            return (lo + MASK + 1, hi + MASK + 1) if hi < 0 else UNSIGNED
        return lo, hi


@dataclass(frozen=True, slots=True)
class Phi:
    slot: int
    initial: Value
    backedge: Value
    result: Value


@dataclass(frozen=True, slots=True)
class Recipe:
    value: Value
    code: tuple
    total: bool     # No trap and no dependency on another operand stack entry
    folds: int = 0
    copies: int = 0
    constants: int = 0


@dataclass(frozen=True, slots=True)
class Summary:
    actions: list
    phis: tuple[Phi, ...]
    values: int
    folds: int
    copies: int
    constants: int


def _quotient(a, b):
    q = abs(a) // abs(b)
    return -q if (a < 0) != (b < 0) else q


def _transfer(op, left, right):
    """Return the interval on successful paths, and whether this op is total."""
    kind, result = classify(op)
    if kind == "f64":
        # Neither a finite input nor commutativity can be assumed for raw CHV1.
        return (BOOL if result == "bool" else None), False
    a, b = left.view(kind)
    c, d = right.view(kind)
    same = left.number == right.number
    if op in (26, 27, 67):
        if same or a == b == c == d:
            bit = int(op == 26)
        elif b < c:
            bit = int(op != 26)
        elif a > d or (op != 26 and a == d):
            bit = 0
        else:
            return BOOL, True
        return (bit, bit), True
    if same and op in (22, 63, 61):
        return (0, 0), True
    if op in (62, 63, 64):
        bounds = signed_range(op, (a, b), (c, d))
        return bounds or SIGNED, bounds is not None
    if op in (21, 22, 23, 61):
        if op == 21:
            lo, hi = a+c, b+d
        elif op == 22:
            lo, hi = a-d, b-c
        elif op == 23:
            lo, hi = a*c, b*d
        elif a == b and c == d:
            lo = hi = a ^ c
        else:
            return UNSIGNED, True
        # An interval spanning a wrap point has two disjoint pieces.
        if lo >> 64 != hi >> 64:
            return UNSIGNED, True
        return (lo & MASK, hi & MASK), True
    if op in (24, 25, 65, 66):
        if c <= 0 <= d or (kind == "i64" and a == MIN and c <= -1 <= d):
            return (SIGNED if kind == "i64" else UNSIGNED), False
        if op in (24, 65):
            qs = [_quotient(x, y) for x in (a, b) for y in (c, d)]
            return (min(qs), max(qs)), True
        if a == b and c == d:
            r = a - _quotient(a, c) * c
            return (r, r), True
        m = max(abs(c), abs(d)) - 1
        return (max(-m, min(a, 0)), min(m, max(b, 0))), True
    raise ValueError("unsupported numeric instruction")


def _identity(op, left, right):
    """Index of a surviving operand for a bit-exact integer identity."""
    if op in (21, 22, 61, 62, 63) and right == (0, 0):
        return 0
    if op in (23, 24, 64, 65) and right == (1, 1):
        return 0
    if op in (21, 61, 62) and left == (0, 0):
        return 1
    if op in (23, 64) and left == (1, 1):
        return 1


def _reference_analyze(actions):
    """Build the guarded loop's scalar SSA. Never expand a prior definition.

    The frame contains at most 63 user slots. One value per action, plus
    bounded inputs and phis. The rewrite can only shorten the original body.
    """
    facts = induction(actions)
    if not facts or len(actions) > 160:
        return
    counter, limit = facts
    carried, written = set(), set()
    for kind, arg in actions:
        if kind in ("read", "write") and not 1 <= arg <= 63:
            return
        if kind == "write":
            written.add(arg)
        elif kind == "read" and arg not in written:
            carried.add(arg)
    carried &= written
    table = {}

    def define(key, kind="bits", interval=None):
        if key not in table:
            table[key] = Value(len(table), kind, interval)
        return table[key]

    first, entry = {}, {}
    for slot in sorted(carried):
        first[slot] = define(("entry", slot))
        # Only the canonical counter is narrowed. The emitter proves the
        # entry nonnegative and the signed test guards every executed body.
        if slot == counter:
            entry[slot] = define(("phi", slot), "i64", (0, limit-1))
        else:
            entry[slot] = define(("phi", slot))
    names = dict(entry)
    stack = []
    out = list(actions[:4])
    folds = copies = constants = 0

    for action in actions[4:-4]:
        kind, arg = action
        if kind == "read":
            if arg not in names:
                names[arg] = define(("entry", arg))
            item = Recipe(names[arg], (action,), True)
        elif kind == "imm" and 0 <= arg <= MASK:
            item = Recipe(define(action,"bits",(arg,arg)), (action,), True)
        elif kind == "dup" and stack:
            # Removing the producer while keeping DUP could read a different
            # virtual slot. Keep the consuming subtree intact.
            item = Recipe(stack[-1].value, (action,), False)
        elif kind == "write" and len(stack) == 1:
            item = stack.pop()
            out.extend(item.code)
            out.append(action)
            folds += item.folds
            copies += item.copies
            constants += item.constants
            names[arg] = item.value
            continue
        elif kind == "itof" and stack:
            prior = stack.pop()
            value = define(("itof",prior.value.number), "f64")
            item = Recipe(value, prior.code+(action,), False, prior.folds, prior.copies, prior.constants)
        elif kind == "math" and len(stack) >= 2 and classify(arg) and arg != 76:
            right, left = stack.pop(), stack.pop()
            a, b = left.value, right.value
            view, result = classify(arg)
            bounds, safe = _transfer(arg, a, b)
            key = ("math",arg,view,result,a.number,b.number)
            value = define(key, result, bounds)
            total = safe and left.total and right.total
            f = left.folds + right.folds
            c = left.copies + right.copies
            if total and bounds is not None and bounds[0] == bounds[1]:
                word = bounds[0] & MASK
                item = Recipe(value, (("imm",word),), True, f+1, c)
            elif total and (copy := _identity(arg, a.view(view), b.view(view))) is not None:
                old = (left, right)[copy]
                item = Recipe(old.value, old.code, True, f, c+1, old.constants)
            else:
                lhs, rhs = left.code, right.code
                propagated = left.constants + right.constants
                # A prior store dominates the current read in this iteration.
                # CHN3 can then prove a checked operation needs no overflow
                # jump, or use an exact reciprocal for a positive divisor.
                if total and arg in (62, 63, 64, 65, 66):
                    x, y = a.view("i64")
                    lo, hi = b.view("i64")
                    if arg <= 64 and x == y and lhs[0][0] == "read" and len(lhs) == 1:
                        lhs = (("imm", x & MASK),)
                        propagated += 1
                    if (lo == hi and rhs[0][0] == "read" and len(rhs) == 1 and
                            (arg <= 64 or 0 <= x <= y < 1<<32 and 1 <= lo < 1<<32)):
                        rhs = (("imm", lo & MASK),)
                        propagated += 1
                item = Recipe(value, lhs+rhs+(action,), total, f, c, propagated)
        else:
            return
        stack.append(item)

    if stack:
        return
    # Keep the induction update byte-for-byte, even when the same expression
    # is available in a local, so that the entry and exit guards stay valid.
    out.extend(actions[-4:])
    names[counter] = define(("step",counter), "i64", (1,limit))
    phis = tuple(Phi(slot,first[slot],names[slot],value) for slot,value in entry.items())
    return Summary(out, phis, len(table), folds, copies, constants)


# The backend exchanges bounded records with one worker per compiler process.
# An empty result is distinct from failure: declining optimization is normal.
import atexit
import os
from pathlib import Path
import select
import struct
import subprocess
import sys
import threading
import time

_ROOT = Path(__file__).resolve().parents[1]
_TAGS = ("", "read", "imm", "math", "dup", "write", "exit", "itof")
_IDS = {k:i for i,k in enumerate(_TAGS) if i}
_KINDS = ("bits", "i64", "u64", "bool", "f64")
_ITEM = struct.Struct("<BQ")
_HEADER = struct.Struct("<4sBBBB")
_RANGE = struct.Struct("<QQ")
_lock = threading.Lock()
_worker = None
_worker_key = None


def _close():
    global _worker, _worker_key
    proc, key = _worker, _worker_key
    _worker = _worker_key = None
    if proc is None:
        return
    proc.stdin.close()
    proc.stdout.close()
    if key[0] == os.getpid():
        try:
            proc.wait(timeout=0.25)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


atexit.register(_close)


def _after_fork():
    global _lock
    _lock = threading.Lock()
    _close()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_after_fork)


def _exchange(tool, payload):
    global _worker, _worker_key
    st = tool.stat()
    key = os.getpid(), tool, st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns
    if _worker_key != key or _worker is None or _worker.poll() is not None:
        _close()
        _worker = subprocess.Popen([tool], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, bufsize=0)
        _worker_key = key
    deadline = time.monotonic()+5
    def read(n):
        buf = bytearray()
        while len(buf)<n:
            if not select.select([_worker.stdout],[],[],max(0,deadline-time.monotonic()))[0]:
                raise TimeoutError("response timed out")
            chunk = os.read(_worker.stdout.fileno(), n-len(buf))
            if not chunk:
                raise ValueError("short worker reply")
            buf.extend(chunk)
        return bytes(buf)
    if _worker.stdin.write(payload)!=len(payload):
        raise ValueError("short request")
    magic,n = struct.unpack("<4sH", read(6))
    if magic!=b"SSO1" or not 9<=n<=8192:
        raise ValueError("invalid worker reply")
    return read(n-6)


def _check(ok):
    if not ok:
        raise ValueError("invalid SSA descriptor")


def _valid(tag, arg):
    if type(arg) is not int or not 0<=arg<=MASK:
        return False
    if tag in (1,5):
        return 1<=arg<=63
    if tag==2:
        return True
    if tag==3:
        return arg in _SIGNATURES and arg!=76
    return tag in (4,6,7) and arg==0


def _encode(actions):
    data = bytearray()
    for name,arg in actions:
        tag = _IDS.get(name)
        if not _valid(tag,arg):
            return None
        data.extend(_ITEM.pack(tag,arg))
    return data


def _decode(data,mode,actions,alternative):
    offset = 0
    def byte():
        nonlocal offset
        x=data[offset]
        offset+=1
        return x
    def u16():
        return byte() + 256*byte()
    def sequence(source,typed=False):
        nonlocal offset
        n=byte()
        _check(0<n<=len(source))
        out=[]
        for _ in range(n):
            tag,arg=_ITEM.unpack_from(data,offset)
            offset+=_ITEM.size
            _check(_valid(tag,arg))
            out.append((_TAGS[tag],arg))
        split=source.index(("exit",0))+1
        _check(out[:split]==source[:split])
        _check([a for k,a in source if k=="write"]==[a for k,a in out if k=="write"])
        if typed:
            _check(out[-4:]==source[-4:])
        level=0
        for kind,arg in out[split:]:
            if kind in ("imm","read"):
                level+=1
            elif kind=="math":
                _check(level>=2)
                level-=1
            elif kind=="dup":
                _check(level>0)
                level+=1
            elif kind=="itof":
                _check(level>0)
            elif kind=="write":
                _check(level==1)
                level=0
            else:
                _check(False)
        _check(level==0)
        return out
    def value():
        nonlocal offset
        index,kind,known=u16(),byte(),byte()
        _check(index<values and kind<len(_KINDS) and known<=1)
        interval=None
        if known:
            lo,hi=_RANGE.unpack_from(data,offset)
            offset+=_RANGE.size
            if kind==1:
                lo=lo if lo<=MAX else lo-(1<<64)
                hi=hi if hi<=MAX else hi-(1<<64)
            _check(lo<=hi and kind!=4 and (kind!=3 or hi<=1))
            interval=(lo,hi)
        return Value(index,_KINDS[kind],interval)
    exact=None
    reused=byte()
    if reused:
        values=u16()
        _check(mode!=1 and 1<=values<=320)
        out=sequence(actions)
        _check(reused==sum(k=="math" for k,_ in actions)-sum(k=="math" for k,_ in out))
        exact=out,values,reused
    selected=byte()
    _check(selected==int(bool(exact)) or (selected==2 and alternative and mode==2))
    source=alternative[0] if selected==2 else exact[0] if selected else actions
    typed=byte()
    _check(typed in (0,1) and not (mode==0 and typed))
    summary=None
    if typed:
        values,folds,copies,constants=u16(),byte(),byte(),byte()
        _check(1<=values<=320 and max(folds,copies,constants)<=len(source))
        result=sequence(source,True)
        facts=induction(source)
        _check(facts and induction(result)==facts)
        phis=[]
        while True:
            slot=byte()
            if slot==0:break
            _check(1<=slot<=63 and (not phis or phis[-1].slot<slot))
            phi=Phi(slot,value(),value(),value())
            _check(phi.initial.kind=="bits" and phi.initial.interval is None)
            phis.append(phi)
        _check(any(p.slot==facts.slot and p.result.interval==(0,facts.bound-1) for p in phis))
        summary=Summary(result,tuple(phis),values,folds,copies,constants)
    _check(offset==len(data))
    return exact,selected,summary


def _native(mode,actions,alternative=None):
    policy=os.getenv("KUN_NATIVE_PASSES","auto")
    if policy not in ("required","off","auto"):
        raise ValueError("KUN_NATIVE_PASSES requires auto, off or required")
    operation=("number","types","number+types")[mode]
    trace=os.getenv("KUN_PASS_TRACE")=="1"
    if policy=="off":
        if trace: print(f"Kun pass ssa engine=python op={operation} reason=off",file=sys.stderr)
        return None
    other=alternative[0] if alternative else ()
    if len(actions)>160 or len(other)>160:
        return (None,0,None)
    a,b=_encode(actions),_encode(other)
    if a is None or b is None:
        return (None,0,None)
    payload=_HEADER.pack(b'SSA1',mode,len(actions),len(other),alternative[2] if alternative else 0)+a+b
    tool=Path(os.getenv("KUN_BOOTSTRAP_ROOT") or _ROOT/"bin")/"kun-ssa"
    with _lock:
        try:
            data=_exchange(tool.resolve(),payload)
            result=_decode(data,mode,actions,alternative)
        except (OSError,IndexError,ValueError,struct.error,subprocess.SubprocessError) as exc:
            _close()
            if policy=="required":
                raise RuntimeError(f"required Kun SSA pass unavailable: {exc}") from exc
            if trace:print(f"Kun pass ssa engine=python op={operation} reason={exc}",file=sys.stderr)
            return None
    if trace:
        print(f"Kun pass ssa engine=kun op={operation} actions={len(actions)} "
              f"typed={int(result[2] is not None)} path={tool}",file=sys.stderr)
    return result


def analyze(actions):
    reply=_native(1,actions)
    return _reference_analyze(actions) if reply is None else reply[2]
