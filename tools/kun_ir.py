"""Shared Feed IR, control-flow index and checked counted-loop representation."""
from __future__ import annotations
from dataclasses import dataclass, field
from collections import Counter
from typing import NamedTuple

from pathlib import Path
import os
import struct
import subprocess
import sys

_ROOT = Path(__file__).resolve().parents[1]
_U32 = struct.Struct("<I")
_INST = struct.Struct("<BI")
_PAIR = struct.Struct("<II")
_OP = {"BEGIN":7, "END":8, "JMP":28, "JZ":29, "CALL":30,
       "RET":31, "HALT":37, "HALTV":44}


def _native(op, encode, decode):
    """Choose once per invocation. The Python reference runs only on fallback."""
    mode = os.environ.get("KUN_NATIVE_PASSES", "auto")
    trace = os.environ.get("KUN_PASS_TRACE") == "1"
    if mode not in ("auto","off","required"):
        raise ValueError("KUN_NATIVE_PASSES must be auto, off or required")
    if mode == "off":
        if trace: print(f"Kun pass kun-ir {op} python (off)", file=sys.stderr)
        return None
    tool = Path(os.environ.get("KUN_BOOTSTRAP_ROOT") or (_ROOT/"bin"))/"kun-ir"
    try:
        if not tool.is_file():
            raise FileNotFoundError(str(tool))
        payload = encode()
        from kun_pass_ipc import invoke
        output,n,via = invoke(tool,'ir',payload,decode,30,4194317)
    except (OSError, ValueError, OverflowError, struct.error, subprocess.TimeoutExpired) as exc:
        if mode == "required":
            raise RuntimeError(f"kun-ir {op} failed ({tool}): {exc}") from exc
        if trace: print(f"Kun pass kun-ir {op} python fallback ({exc})", file=sys.stderr)
        return None
    if trace:
        print(f"Kun pass kun-ir {op} native {tool} in={len(payload)} out={n} transport={via}",
              file=sys.stderr)
    return output


def _graph_request(blocks):
    # IDs are spelling tokens, never block offsets. The standalone pass
    # resolves all definitions, finds roots and creates its own edges.
    result = bytearray(b"KIG1"+_U32.pack(len(blocks))+bytes(8))
    symbols = {}
    refs = 0
    pack = _U32.pack
    for block in blocks:
        result.append(int(block.metadata) | (int(block.guard)<<1))
        result.extend(pack(len(block.labels)))
        for name in block.labels:
            token = symbols.setdefault(name,len(symbols)+1)
            result.extend(pack(token | (int(name.startswith("@"))<<31)))
        result.extend(pack(len(block.code)))
        for ins in block.code:
            tag = _OP.get(ins.op,0)
            result.append(tag)
            if tag in (28,29,30):
                result.extend(pack(symbols.setdefault(ins.arg,len(symbols)+1)))
                refs += 1
    _PAIR.pack_into(result,8,len(symbols),refs)
    return result


def _graph_result(data,n):
    if (len(data)!=8+n or data[:4]!=b"KGO1" or _U32.unpack_from(data,4)[0]!=n
            or data.count(0,8)+data.count(1,8)!=n or (n and not data[8])):
        raise ValueError("bad graph response")
    return {i for i,b in enumerate(memoryview(data)[8:]) if b}


def _flow_request(code):
    return b"KIF1"+b"".join(_INST.pack(*inst) for inst in code)


def _flow_result(data,size,positions,cls):
    if len(data)<13 or data[:4]!=b"KFO1" or data[4]>1:
        raise ValueError("bad flow header")
    nc,nl = _PAIR.unpack_from(data,5)
    if nc>size or nl>size or len(data)!=13+8*(nc+nl):
        raise ValueError("bad flow length")
    end=13+nc*8
    edges = Counter(dict(_PAIR.iter_unpack(memoryview(data)[13:end])))
    if len(edges)!=nc or any(not v for v in edges.values()) or sum(edges.values())>size:
        raise ValueError("bad edge histogram")
    loops=[]
    prev=-1
    for head,stop in _PAIR.iter_unpack(memoryview(data)[end:]):
        if not (prev<stop<size and 0<stop-head<=640 and head in edges):
            raise ValueError("bad loop descriptor")
        loops.append(Region(head,stop,positions[head] if positions else GENERATED))
        prev=stop
    return cls(edges,tuple(loops),bool(data[4]))


BRANCH = {"JMP", "JZ", "CALL"}
STOPS = {"JMP", "RET", "HALT", "HALTV"}


@dataclass(frozen=True, slots=True)
class Position:
    row: int
    col: int
    name: str


GENERATED = Position(0, 0, "-")


@dataclass(frozen=True, slots=True)
class Inst:
    op: str
    arg: int | str | None
    pos: Position

    def asm(self):
        return self.op if self.arg is None else f"{self.op} {self.arg}"


@dataclass(slots=True)
class Block:
    labels: list[str] = field(default_factory=list)
    code: list[Inst] = field(default_factory=list)
    metadata: bool = False
    guard: bool = False

    def last_op(self):
        return self.code[-1].op if self.code else ""


class Graph:
    """Control-flow and direct-call edges. Each block has one entry address."""
    def __init__(self, blocks):
        self.blocks = blocks
        self.index = {name: i for i, b in enumerate(blocks) for name in b.labels}

    def edges(self, i):
        b = self.blocks[i]
        if b.metadata:
            return  # ABI words are read by the linker, never executed.
        for inst in b.code:
            if inst.op in BRANCH and inst.arg in self.index:
                yield self.index[inst.arg]
        if b.last_op() not in STOPS and i+1 < len(self.blocks):
            yield i+1

    def live(self):
        answer = _native('Graph.live',lambda:_graph_request(self.blocks),
                         lambda data:_graph_result(data,len(self.blocks)))
        return answer if answer is not None else self._reference_live()

    def _reference_live(self):
        pending = [0] if self.blocks else []
        for i,b in enumerate(self.blocks):
            # An external symbol is a possible root even for a library with no
            # main. Unresolved references retain link-time validation in CHO1.
            if (b.metadata or b.guard or any(n.startswith("@") for n in b.labels)
                    or any(x.op in BRANCH and x.arg not in self.index for x in b.code)):
                pending.append(i)
            if b.last_op() in ("BEGIN", "END"):
                # This optimizer handles generated high-level control flow.
                # Never prune either half of a low-level tape loop.
                return set(range(len(self.blocks)))
        seen = set()
        while pending:
            i = pending.pop()
            if i not in seen:
                seen.add(i)
                pending.extend(self.edges(i))
        return seen


    def sources(self):
        """Source order after DCE. Final CHV1 remains authoritative for edges."""
        return tuple(inst.pos for b in self.blocks for inst in b.code)


class Induction(NamedTuple):
    slot: int
    bound: int


def induction(actions):
    """A fact about the IR only. Profitability is up to the consuming pass."""
    if len(actions) < 8:
        return
    kind, counter = actions[0]
    op, limit = actions[1]
    if (kind == "read" and op == "imm" and 0 < limit < 1 << 32
            and actions[2:4] == [("math", 67), ("exit", 0)]
            and actions[-4:] == [("read", counter), ("imm", 1),
                                ("math", 62), ("write", counter)]
            and actions.count(("write", counter)) == 1):
        return Induction(counter, limit)


@dataclass(frozen=True, slots=True)
class Region:
    head: int
    stop: int
    source: Position = GENERATED

    @property
    def exit(self):
        return self.stop + 1


@dataclass(frozen=True, slots=True)
class Flow:
    incoming: Counter
    loops: tuple[Region, ...]
    tape: bool

    @classmethod
    def decode(cls, code, graph=None):
        # Resolve addresses after final relocation. A stale position map is
        # never a reason to optimize or authority for any control-flow fact.
        positions = graph.sources() if graph is not None else ()
        # Both assemblers append one implicit HALT 0 after the Feed image.
        if positions and len(positions)+1 == len(code) and code[-1] == (37,0):
            positions += (GENERATED,)
        if len(positions)!=len(code):
            positions=()
        answer = _native('Flow.decode',lambda:_flow_request(code),
                         lambda data:_flow_result(data,len(code),positions,cls))
        if answer is not None:
            return answer
        return cls._reference_decode(code,positions)

    @classmethod
    def _reference_decode(cls,code,positions):
        with_source = len(positions) == len(code)
        edges, loops, tape = Counter(), [], False
        for pc, (op, arg) in enumerate(code):
            if op in (28, 29, 30):
                edges[arg] += 1
                if op == 28 and 0 < pc - arg <= 640:
                    loops.append(Region(arg, pc, positions[arg] if with_source else GENERATED))
            elif op in (7, 8):
                tape = True
        return cls(edges, tuple(loops), tape)


@dataclass(frozen=True, slots=True)
class Bound:
    kind: str                 # imm, var, len
    value: int                # immediate or frame slot
    inclusive: bool = False
    trim: int = 0            # signed exclusive end = value - trim (windows only)


@dataclass(frozen=True, slots=True)
class LoopIR:
    """Read-only view in original PC space. Step is exactly checked int64 +1.

    A header can have one additional internal short-circuit edge. Reads of
    live array lengths require the KFC root guard. Guarded forms must enter
    with 0 <= i < end and a representable final condition at i == end.
    """
    region: Region
    index: int
    bound: Bound
    body: int
    tail: int
    proof: str
    guarded: bool = False
    join: int = -1
    other_length: int = 0

    def edges_match(self, incoming, internal):
        return all(incoming[k] == internal.get(k, 0) + (k == self.join)
                   for k in range(self.region.head + 1, self.region.exit))

    @property
    def simple_scalar(self):
        return self.bound.kind == "imm" and self.bound.value > 0 and not self.other_length and not self.bound.trim

