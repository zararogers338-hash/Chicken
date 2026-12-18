"""Conservative memory versioning and affine subscript ranges for B-29.

CHV1 cells have no implicit numeric conversion. A proven load/store is a
64-bit bit copy, and the signedness of its consumers remains opcode-specific.
"""
from dataclasses import dataclass
from typing import NamedTuple

MAX_SHIFT = 65535


class Range(NamedTuple):
    low: int
    high: int


def displacement(expr, index):
    """Recognize a single checked i +/- constant. Reject wrapping math."""
    cursor = ("var", index)
    if expr == cursor:
        return 0
    if len(expr) != 3:
        raise ValueError("non-affine subscript")
    op, lhs, rhs = expr
    if op == "add" and rhs == cursor:
        lhs, rhs = rhs, lhs
    if (op not in ("add","sub") or lhs != cursor or rhs[0] != "imm"
            or not 0 <= rhs[1] <= MAX_SHIFT):
        raise ValueError("subscript not a checked unit-stride offset")
    return rhs[1] if op == "add" else -rhs[1]


def location(expr):
    if expr[0] == "get":
        return expr[1], 0
    if expr[0] == "at":
        return expr[1]


def address(reg, delta):
    return f"[{reg}+rdi*8{8*delta:+d}]" if delta else f"[{reg}+rdi*8]"


@dataclass
class Memory:
    ranges: dict
    read_only: bool = True
    versions: int = 1
    reused: int = 0
    last_delta: int = 0
    accesses: int = 0

    def record(self, base, offset, writing):
        span = self.ranges.get(base,Range(offset,offset))
        self.ranges[base] = Range(min(span.low,offset),max(span.high,offset))
        self.read_only &= not writing
        self.last_delta = offset
        self.accesses += 1

    @property
    def shifted(self):
        return any(row.low or row.high for row in self.ranges.values())

    def check(self, put, registers, slow):
        # i is nonnegative. The strict end in rax is already checked for
        # emptiness. Validate ALL addresses, including those on a conditional
        # edge, before committing any changes. end+hi is exclusive.
        for k,reg in registers.items():
            lo,hi = self.ranges[k]
            if lo < 0:
                put(f"cmp rdi,{-lo}", f"jb {slow}")
            if hi:
                put(f"lea rdx,[rax{hi:+d}]", f"cmp rdx,[{reg}-8]", f"ja {slow}")
            else:
                put(f"cmp rax,[{reg}-8]", f"ja {slow}")

    def forward(self, sequence):
        """One conservative memory domain for all potentially aliased bases.

        Only forward bits from a named, still-live SSA definition. Any write
        versions the entire heap (two different parameters may alias), and
        joins invalidate available values. Nothing survives a loop back edge.
        """
        available = {}
        versions = {}
        out = []

        def use(x):
            loc = location(x)
            if loc is not None:
                found = available.get((self.versions,loc))
                if found:
                    slot, birth = found
                    if versions.get(slot,0) == birth:
                        self.reused += 1
                        return ("var",slot)
            if len(x)==3:
                return (x[0],use(x[1]),use(x[2]))
            return x

        for kind,k,expr in sequence:
            value = use(expr)
            if kind == "set":
                versions[k] = versions.get(k,0)+1
                loc = location(expr)
                if loc is not None:
                    available[self.versions,loc] = (k,versions[k])
            elif kind in ("put","put_at"):
                self.versions += 1
                available.clear()
                if value[0]=="var":
                    loc = (k,0) if kind=="put" else k
                    available[self.versions,loc] = (value[1],versions.get(value[1],0))
            elif kind in ("label","goto","false","exit_if"):
                available.clear()
            out.append((kind,k,value))
        return out


def conditional_increments(seq):
    """Fuse an isolated pure test and a single checked increment.

    Keep all branch labels and reject alternate entries or extra stores.
    If the predicate is false adding zero cannot trap. No arithmetic operand
    in a predicate can raise: only guarded loads, locals and literals qualify.
    """
    out = []
    for j, (kind, target, cond) in enumerate(seq):
        if kind != "false" or j+2>=len(seq):
            continue
        action,slot,expr = seq[j+1]
        if action!="set" or expr not in (("add",("var",slot),("imm",1)),
                                         ("add",("imm",1),("var",slot))):
            continue
        end = j+2
        if seq[end][:2] == ("goto",target):
            end += 1
        if end>=len(seq) or seq[end][:2]!=("label",target):
            continue
        terms = cond[1:] if cond[0]=="all" else (cond,)
        if any(t[0] not in ("l","ge","e","ne") or
               any(x[0] not in ("var","imm","get","at") or
                   (x[0]=="imm" and x[1]>=1<<31) for x in t[1:]) for t in terms):
            continue
        out.append((j,slot,end))
    return {start:(slot,end) for start,slot,end in out}
