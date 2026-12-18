"""Kun/Chicken stack IR and conservative optimizer for compiler-generated Feed.

The code generator uses symbolic labels. Only chicken-feed and the CHO1
linker assign addresses. Never treat a numeric value as a target PC.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import os
import sys

from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kfc_abi as K
from kun_ir import BRANCH, STOPS, Block, Graph, Inst, Position, GENERATED

MAX_LITERAL = (1 << 32) - 1
U64 = (1 << 64) - 1
SIGN = 1 << 63
HEAP = K.CORE_CELLS
ARG_MAX = {"LIT": MAX_LITERAL, "HALT": 255, "FDREAD": 1023,
           "LOAD": HEAP - 1, "STORE": HEAP - 1}
CUT = STOPS | {"JZ", "BEGIN", "END"}
INTEGER = {"ADD", "SUB", "MUL", "DIV", "MOD", "EQ", "LT", "XOR",
           "IADD", "ISUB", "IMUL", "IDIV", "IMOD", "ILT"}
IDENTITY = {"ADD": 0, "SUB": 0, "MUL": 1, "DIV": 1, "XOR": 0,
            "IADD": 0, "ISUB": 0, "IMUL": 1, "IDIV": 1}
PRODUCERS = INTEGER | {"LIT", "LOAD", "GET", "DUP", "READ", "FDREAD", "TLOAD", "FDR"}
SIMPLE = INTEGER | set("""
    INC DOUBLE COUNT SING DEC ZERO BEGIN END RIGHT LEFT LISTEN
    GET PUT RET READ WRITE DUP DROP PRINT ERR TLOAD TSTORE FDR HALTV
    OPEN PIX SHOW KEY TICKS WAIT FHASH CLOSE FOPENR FNEW FWRITE FCLOSE FREADN FWRITN
    IPRINT FADD FSUB FMUL FDIV FLT FEQ FPRINT ITOF FTOI UTOF FTOU
""".split())

# One file/line/function triple delimits an optimization region. The column on
# a synthesized literal is the original operator's column, not its left child.
@dataclass(slots=True)
class Stats:
    folded: int = 0
    identity: int = 0
    branches: int = 0
    dead: int = 0
    jumps: int = 0
    direct: int = 0
    resets: int = 0
    inlined: int = 0
    clean_resets: int = 0
    forwarded: int = 0
    scalar_slots: int = 0
    cfg_inline: int = 0
    access_inline: int = 0
    light_frames: int = 0
    tail_edges: int = 0

    def summary(self):
        return (f"folded={self.folded} identity={self.identity} branches={self.branches} "
                f"dead_blocks={self.dead} jumps={self.jumps} direct_loads={self.direct} "
                f"duplicate_resets={self.resets} inlined={self.inlined} "
                f"scalar_slots={self.scalar_slots} clean_resets={self.clean_resets} "
                f"forwarded={self.forwarded} cfg_inline={self.cfg_inline} "
                f"access_inline={self.access_inline} light_frames={self.light_frames} tail_edges={self.tail_edges}")


def decimal(text, limit, row):
    if not text.isascii() or not text.isdecimal() or len(text) > 10 or int(text) > limit:
        raise ValueError(f"feed line {row}: invalid operand {text[:48]!r}")
    return int(text)


class ParsedFeed(str):
    """One unit only. Positions and instructions are frozen. Passes may
    edit the label and instruction lists in their own private block views."""
    def __new__(cls, source):
        text = super().__new__(cls, source)
        text.snapshot = tuple((tuple(b.labels), tuple(b.code), b.metadata, b.guard)
                              for b in parse(source))
        return text

def parse(feed: str) -> list[Block]:
    if isinstance(feed, ParsedFeed):
        return [Block(list(tags),list(code),meta,guard)
                for tags,code,meta,guard in feed.snapshot]
    blocks = []
    block = Block()
    defined = set()
    pos = GENERATED
    tape_depth = 0
    for n, line in enumerate(feed.split("\n"), 1):
        line = line.strip(" \r\t")
        if line.startswith("#@ "):
            coord = line.split()
            if len(coord) != 4:
                raise ValueError(f"feed line {n}: invalid source marker")
            pos = Position(decimal(coord[1], MAX_LITERAL, n), decimal(coord[2], MAX_LITERAL, n), coord[3])
            continue
        fields = line.partition("#")[0].split()
        if not fields:
            continue
        op = fields[0]
        if op in ARG_MAX and len(fields) == 2:
            arg = decimal(fields[1], ARG_MAX[op], n)
        elif op in BRANCH | {"LABEL"} and len(fields) == 2:
            arg = fields[1]
            if arg.startswith("@"):
                decimal(arg[1:], 8191, n)
            elif not (arg.isascii() and arg.isprintable() and len(arg) <= 32):
                raise ValueError(f"feed line {n}: invalid label")
        elif op in SIMPLE and len(fields) == 1:
            arg = None
        else:
            raise ValueError(f"feed line {n}: unsupported instruction or operand count for {op[:48]!r}")
        if op == "LABEL":
            if arg in defined:
                raise ValueError(f"feed line {n}: duplicate label {arg}")
            defined.add(arg)
            if block.code:
                blocks.append(block)
                block = Block()
            block.labels.append(arg)
            continue
        if op in ("BEGIN", "END"):
            tape_depth += 1 if op == "BEGIN" else -1
            if tape_depth < 0:
                raise ValueError(f"feed line {n}: unmatched END")
        block.code.append(Inst(op, arg, pos))
        if op in CUT:
            blocks.append(block)
            block = Block()
    if tape_depth:
        raise ValueError("unmatched BEGIN")
    if block.labels or block.code:
        blocks.append(block)

    # KFC2 and typed external signatures are encoded after a jump as literal
    # instructions that the linker inspects even though the VM skips them.
    for i, b in enumerate(blocks):
        if (i and not b.labels and blocks[i-1].last_op() == "JMP" and b.code
                and all(x.op == "LIT" for x in b.code)
                and b.code[0].op == "LIT" and b.code[0].arg in (1262895922, 1262895923, 1262895924, 1262895925, 1128813652)):
            b.metadata = True
            blocks[i-1].guard = True
    if blocks and len(blocks[0].code) >= 5:
        prefix = [x.asm() for x in blocks[0].code[:5]]
        if (prefix[:2] == [f"LIT {K.FRAME_BASE}", "STORE 0"] and prefix[2].startswith("LIT ")
                and prefix[3] == "STORE 2" and prefix[4].startswith("JMP ")):
            blocks[0].guard = True
    return blocks


def evaluate(op: str, a: int, b: int) -> int | None:
    """Fold integer operations using CHV1 semantics; never fold a fault."""
    signed = op.startswith("I")
    if signed:
        a = a if a < SIGN else a - (1 << 64)
        b = b if b < SIGN else b - (1 << 64)
        op = op[1:]
    if op == "ADD":
        result = a + b
    elif op == "SUB":
        result = a - b
    elif op == "MUL":
        result = a * b
    elif op in ("DIV", "MOD"):
        if b == 0 or (signed and a == -SIGN and b == -1):
            return None
        q = abs(a) // abs(b)
        if (a < 0) != (b < 0):
            q = -q
        result = q if op == "DIV" else a - q*b
    elif op == "LT":
        result = int(a < b)
    elif op == "EQ":
        result = int(a == b)
    elif op == "XOR":
        result = a ^ b
    else:
        return None
    if signed and not -SIGN <= result < SIGN:
        return None
    return result & U64


def simplify(b: Block, stats: Stats, neutral_reset: bool, local):
    # Facts describe a suffix of the value stack and the first instruction in
    # the pure expression producing each slot. U64 intermediates may exceed
    # LIT's 32-bit width: retain the original until the result fits again.
    out: list[Inst] = []
    facts: list[tuple[int, int]] = []
    prev = GENERATED
    for inst in b.code:
        op, arg, pos = inst.op, inst.arg, inst.pos
        same = prev.row == pos.row and prev.name == pos.name
        if not same:
            facts.clear()
        prev = pos
        if (op == "CALL" and arg == "gc_reset" and neutral_reset and out and out[-1] == inst):
            # Identical idempotent stores at one point. Keep the first call,
            # both its effect and any fault. No jump can target the second.
            stats.resets += 1
            continue
        if op == "LIT":
            facts.append((arg, len(out)))
        elif op == "DUP" and facts:
            facts.append((facts[-1][0], len(out)))
        elif op in INTEGER and len(facts) >= 2:
            right, _ = facts.pop()
            left, start = facts.pop()
            result = evaluate(op, left, right)
            if result is None:
                facts.clear()
            else:
                facts.append((result, start))
                if result <= MAX_LITERAL:
                    del out[start:]
                    inst = Inst("LIT", result, pos)
                    stats.folded += 1
        elif op in IDENTITY and facts and facts[-1][0] == IDENTITY[op]:
            _, start = facts[-1]
            facts.clear()
            # Retain the evaluation of x, including loads, reads or a trap.
            if (start and out[start-1].op in PRODUCERS and out[start-1].pos.row == pos.row
                    and out[start-1].pos.name == pos.name):
                del out[start:]
                stats.identity += 1
                continue
        elif op == "GET" and facts and facts[-1][0] < HEAP:
            addr, start = facts[-1]
            del out[start:]
            inst = Inst("LOAD", addr, pos)
            stats.direct += 1
            facts.clear()
        elif op == "JZ" and facts and arg in local:
            condition, start = facts[-1]
            del out[start:]
            stats.branches += 1
            if not condition:
                out.append(Inst("JMP", arg, pos))
            break
        elif (op == "JZ" and arg in local and neutral_reset and len(out) >= 2 and
              out[-1].op == "CALL" and out[-1].arg == "gc_reset" and
              out[-2].op == "LIT" and out[-2].pos == out[-1].pos == pos):
            # The compiler inserts a stack-neutral reset before an if/while
            # test. Keep its observable heap effect even for a constant test.
            condition = out[-2].arg
            del out[-2]
            stats.branches += 1
            if not condition:
                out.append(Inst("JMP", arg, pos))
            break
        else:
            facts.clear()
        out.append(inst)
    b.code = out


# HCL generated frame ABI. A temporary-root watermark is saved in slot 66
# by gc_enter. Helpers, frame slots and metadata are matched exactly: unknown
# shapes stay on the ordinary call path, including future ABI extensions.
_ENTER = ("LOAD 0", "LIT 65", "ADD", "LIT 0", "PUT",
          "LOAD 0", "LIT 66", "ADD", "LOAD 32", "PUT", "RET")
_GUARD = ("LOAD 0", "STORE 1", "LOAD 0", "LIT 128", "ADD", "DUP",
          f"LIT {K.FRAME_LIMIT}", "LT", "LIT 0", "EQ")
_ENTER_FRAME = ("STORE 0", "LOAD 0", "LOAD 1", "PUT", "LOAD 0", "LIT 64",
                "ADD", "LIT 0", "PUT", "CALL gc_enter")
_LEAVE = ("CALL gc_reset", "LOAD 0", "GET", "STORE 0", "RET")
_MATH = INTEGER | {"FADD", "FSUB", "FMUL", "FDIV", "FLT", "FEQ"}


def slot_read(code, i):
    """Return the local slot of a four-op read, or zero for no match."""
    if i < 0 or i+4 > len(code):
        return 0
    a, b, c, d = code[i:i+4]
    if (a.op == "LOAD" and a.arg == 0 and b.op == "LIT" and 1 <= b.arg <= 63
            and c.op == "ADD" and d.op == "GET"):
        return b.arg
    return 0


def slot_write(code, i):
    if i < 0 or i+6 > len(code):
        return 0
    a, b, c, d, e, f = code[i:i+6]
    if (a.op == "STORE" and a.arg == 1 and b.op == "LOAD" and b.arg == 0
            and c.op == "LIT" and 1 <= c.arg <= 63 and d.op == "ADD"
            and e.op == "LOAD" and e.arg == 1 and f.op == "PUT"):
        return c.arg
    return 0


def scalar_body(code):
    """Recover a closed, straight-line expression on the caller's stack.

    The compiler stores arguments in reverse order in slots N through 1.
    All N arguments must be consumed, in order, before any other operation.
    A second use can duplicate the top. Never re-evaluate an argument, invent
    spill slots, discard a check or hoist an effect. Partial matches fail.
    """
    if not 0 < len(code) <= 88:
        return None
    start = 0
    n = slot_write(code, 0)
    for slot in range(n, 0, -1):
        if slot_write(code, start) != slot:
            return None
        start += 6
    out = []
    stack = []
    skipped = 0
    i = start
    while i < len(code):
        inst = code[i]
        if inst.op == "LOAD":
            slot = slot_read(code, i)
            if not slot or slot > n:
                return None
            if len(stack) < n and not out:
                if slot != len(stack)+1:
                    return None
            elif stack and stack[-1] == slot:
                out.append(Inst("DUP", None, inst.pos))
            else:
                return None
            stack.append(slot)
            i += 4
            continue
        if len(stack) < n and not out:
            return None
        if inst.op == "STORE":
            # One write/read pair consuming a private scalar temporary.
            # The pattern recognizer rejects every other read of this slot,
            # as well as any pointer-producing, branching or escaping code.
            slot = slot_write(code, i)
            if (not stack or slot <= n or i+11 > len(code)
                    or code[i+6].op != "CALL" or code[i+6].arg != "gc_reset"
                    or slot_read(code, i+7) != slot):
                return None
            skipped += 1
            i += 11
            continue
        if inst.op == "LIT":
            stack.append(0)
        elif inst.op in _MATH and len(stack) >= 2:
            stack.pop()
            stack[-1] = 0
        else:
            return None
        out.append(inst)
        i += 1
    if len(stack) != 1 or len(out) > 12 or (len(stack) < n and not out):
        return None
    return out, skipped


def inline_leaves(blocks, graph, stats):
    """Inline private leaf expressions. Preserve the E0311 overflow branch."""
    leaves = {}
    used = set(graph.index)
    used.update(x.arg for b in blocks for x in b.code if x.op in BRANCH)
    for i, block in enumerate(blocks[:-2]):
        if (block.guard or len(block.labels) != 1 or len(block.code) != len(_GUARD)+1
                or block.last_op() != "JZ" or not block.labels[0].startswith("f")
                or not block.labels[0][1:].isdecimal() or not block.code[0].pos.row):
            continue
        if tuple(x.asm() for x in block.code[:-1]) != _GUARD:
            continue
        error, body = blocks[i+1:i+3]
        if (error.labels or error.last_op() != "JMP" or error.code[0].asm() != "CALL hcl_e311"
                or error.code[-1].arg != "hcl_msg311" or body.guard
                or body.labels != [block.code[-1].arg] or len(body.code) > 105):
            continue
        if (tuple(x.asm() for x in body.code[:len(_ENTER_FRAME)]) != _ENTER_FRAME
                or tuple(x.asm() for x in body.code[-len(_LEAVE):]) != _LEAVE):
            continue
        match = scalar_body(body.code[len(_ENTER_FRAME):-len(_LEAVE)])
        if match is not None:
            label = f"kun24_limit_{i}"
            if label not in used:
                leaves[block.labels[0]] = (match, label, error)
                used.add(label)
    if not leaves:
        return blocks
    out = []
    # Limit code growth even if a source file calls the same leaf thousands
    # of times. In particular, do not overflow the fixed-size bytecode image.
    budget = min(8192, max(0, 262143 - sum(len(b.code) for b in blocks)))
    for block in blocks:
        if block.guard or block.metadata:
            out.append(block)
            continue
        ops = []
        labels = block.labels
        for x in block.code:
            target = leaves.get(x.arg) if x.op == "CALL" and x.pos.row else None
            if not target or budget < 3+len(target[0][0]):
                ops.append(x)
                continue
            (expr, skipped), label, failure = target
            if not failure.labels:
                failure.labels.append(label)
            # fp + 128 < 524160 iff fp < 524032 for every legal HCL frame.
            # Use the original function's E0311 diagnostic on deep recursion.
            ops.extend([Inst("LOAD", 0, x.pos), Inst("LIT", K.FRAME_LIMIT - K.FRAME_CELLS, x.pos),
                        Inst("LT", None, x.pos), Inst("JZ", label, x.pos)])
            out.append(Block(labels, ops))
            labels, ops = [], list(expr)
            budget -= len(expr)+3
            stats.inlined += 1
            stats.scalar_slots += skipped
        if ops or labels:
            out.append(Block(labels, ops))
    return out


@dataclass(slots=True)
class ScalarProcedure:
    head: int
    parts: dict[int, list[Inst]]
    calls: set[str]
    weight: int
    returns: int
    holds: int = 0


def scalar_procedures(blocks, graph):
    """Read closed Feed procedures, rejecting every unknown effect.

    Verify each reachable block, including both arms of conditionals. Only
    compiler frame reads/writes count as local memory. Do not infer purity
    from a name, a return type, or an apparently dead use of a pointer.
    """
    found = {}
    allowed = _MATH | {"LIT", "DUP", "DROP", "ITOF", "UTOF", "FTOI", "FTOU"}
    for h, head in enumerate(blocks[:-2]):
        if (head.metadata or head.guard or len(head.labels) != 1 or
                not head.labels[0].startswith("f") or not head.labels[0][1:].isdecimal() or
                len(head.code) != len(_GUARD)+1 or not head.code[0].pos.row or
                head.last_op() != "JZ" or tuple(x.asm() for x in head.code[:-1]) != _GUARD):
            continue
        fail, entry = blocks[h+1:h+3]
        if (fail.labels or fail.last_op() != "JMP" or fail.code[-1].arg != "hcl_msg311" or
                fail.code[0].asm() != "CALL hcl_e311" or entry.labels != [head.code[-1].arg] or
                tuple(x.asm() for x in entry.code[:len(_ENTER_FRAME)]) != _ENTER_FRAME):
            continue

        parts, calls, pending = {}, set(), [h+2]
        weight = returns = 0
        while pending:
            i = pending.pop()
            if i in parts:
                continue
            if not h+2 <= i < len(blocks) or len(parts) >= 256:
                break
            b = blocks[i]
            if (b.metadata or b.guard or any(not n.startswith("b") or not n[1:].isdecimal()
                                            for n in b.labels)):
                break
            code = b.code[len(_ENTER_FRAME):] if i == h+2 else b.code
            if b.last_op() == "RET":
                if tuple(x.asm() for x in code[-len(_LEAVE):]) != _LEAVE:
                    break
                code = code[:-len(_LEAVE)] + [code[-1]]
                returns += 1
            elif b.last_op() not in STOPS:
                pending.append(i+1)
            else:
                if b.last_op() != "JMP":
                    break
            if b.last_op() in ("JZ", "JMP"):
                dst = graph.index.get(code[-1].arg, -1)
                if dst <= h+2:
                    break
                pending.append(dst)

            compact = []
            j = 0
            while j < len(code):
                op = code[j]
                if op.op == "LOAD" and slot_read(code, j):
                    compact.extend(code[j:j+4])
                    j += 4
                elif op.op == "STORE" and slot_write(code, j):
                    compact.extend(code[j:j+6])
                    j += 6
                elif op.op == "CALL" and op.arg == "gc_reset":
                    j += 1
                elif op.op == "CALL" and op.arg.startswith("f") and op.arg[1:].isdecimal():
                    calls.add(op.arg)
                    compact.append(op)
                    j += 1
                elif op.op in allowed or op.op in ("JZ", "JMP", "RET"):
                    compact.append(op)
                    j += 1
                else:
                    break
            if j != len(code):
                break
            parts[i] = compact
            weight += len(compact)
        else:
            if returns:
                found[head.labels[0]] = ScalarProcedure(h, parts, calls, weight, returns)
    # Greatest fixed point. Pure mutually recursive groups can be kept, but
    # a single external or allocating call invalidates all its ancestors.
    reverse = {}
    for key, item in found.items():
        for callee in item.calls:
            reverse.setdefault(callee, set()).add(key)
    rejected = list(reverse.keys()-found.keys())
    while rejected:
        for owner in reverse[rejected.pop()]:
            if found.pop(owner, None) is not None and owner in reverse:
                rejected.append(owner)
    return found


def known_access_helpers(blocks, graph):
    """Validate shipped KFC, bounds-check and field helpers before pruning roots."""
    from hashlib import sha256
    # The exact helper fingerprint must agree with the skipped unit marker.
    if len(blocks)<2 or not blocks[1].metadata or not blocks[1].code:
        return False
    helpers = {
        1262895922: "ff9329c95efbcff7c0f76b989235e5d9d6d62ec056b6ec340df1817e7f65e47d",
        1262895923: "5f9e4e3573ab2260e189e3f489c0ac1a75bdd0b5e6d28d5caa1622f01920c972",
        1262895924: "df919b73e2d29787d60f93cdd570e9494bd27171d67fa507bbf2bc2ebd92ecff",
        1262895925: "b827ebf84ab291ed03978d37e232f3cd2d18941a87f531983651421e7443b698",
    }
    for start, stop, digest in (
        ("gc_enter", "gc_post", helpers.get(blocks[1].code[0].arg)),
        ("hcl_index", "hcl_errnum", "c661205819c31a9bfdf67719bf9c1f608aac9a832393c8ce78425ceb4ec49149"),
        ("arr_get", "arr_fault", "352274d7e69ff57169e35a79e465184e595f32b62e031710fa577206882e326d"),
    ):
        lo, hi = graph.index.get(start), graph.index.get(stop)
        if lo is None or hi is None or lo >= hi:
            return False
        canonical = "\n".join(emit(blocks[lo:hi]))+"\n"
        if sha256(canonical.encode()).hexdigest() != digest:
            return False
    return True


def accessor_body(blocks, h):
    """Linear nonallocating field/array helper, with checked-index exits only.

    Each call to hcl_index keeps the original bounds check, its JZ, and its
    generated error sequence. Acyclic traversal bounds potential root pushes
    by the number of static holds. Only an inlined fast path drops the holds.
    """
    parts, holds, accesses = {}, 0, 0
    i = h+2
    while i < len(blocks) and i <= h+12:
        b = blocks[i]
        if b.guard or b.metadata or len(b.labels) != 1 or not b.labels[0].startswith("b"):
            return
        src = b.code[len(_ENTER_FRAME):] if i == h+2 else b.code
        if len(src) > 160:
            return
        if b.last_op() == "RET":
            if tuple(x.asm() for x in src[-len(_LEAVE):]) != _LEAVE:
                return
            src = src[:-len(_LEAVE)] + [src[-1]]
        elif (len(src) >= 2 and b.last_op() == "JZ" and src[-2].asm() == "CALL hcl_index"
              and i+2 < len(blocks) and blocks[i+2].labels == [src[-1].arg]):
            err = blocks[i+1]
            if (err.labels or err.last_op() != "JMP" or err.code[-1].arg != "hcl_msg302"
                    or err.code[0].asm() != "CALL hcl_e302" or err.guard or err.metadata):
                return
            parts[i+1] = err.code
        else:
            return
        j, body = 0, []
        while j < len(src):
            x = src[j]
            if x.op == "LOAD" and slot_read(src, j):
                body.extend(src[j:j+4])
                j += 4
                continue
            if x.op == "STORE" and slot_write(src, j):
                body.extend(src[j:j+6])
                j += 6
                continue
            if x.op == "CALL" and x.arg == "gc_reset":
                pass
            elif x.op == "CALL" and x.arg == "gc_local" and body and body[-1].op == "LIT":
                body.pop()
            elif x.op == "CALL" and x.arg == "gc_hold_heap" and body and body[-1].op == "DUP":
                body.pop()
                holds += 1
            elif x.op == "CALL" and x.arg in ("hcl_index", "arr_get", "arr_set"):
                body.append(x)
                accesses += 1
            elif (x.op in _MATH or x.op in ("LIT", "GET", "PUT", "DUP", "DROP", "JZ", "RET",
                                              "ITOF", "UTOF", "FTOI", "FTOU")
                  or (x.op in ("STORE", "LOAD") and x.arg == 5)):
                body.append(x)
            else:
                return
            j += 1
        parts[i] = body
        if b.last_op() == "RET":
            if accesses and holds:
                weight = sum(map(len, parts.values()))
                return ScalarProcedure(h, parts, set(), weight, 1, holds)
            return
        i += 2


def accessor_procedures(blocks):
    leaves = {}
    for h, b in enumerate(blocks[:-2]):
        if (len(b.labels) != 1 or not b.labels[0].startswith("f") or
                not b.labels[0][1:].isdecimal() or len(b.code) != len(_GUARD)+1
                or b.last_op() != "JZ" or not 0 < b.code[0].pos.row < 1000000
                or tuple(x.asm() for x in b.code[:-1]) != _GUARD):
            continue
        fail, entry = blocks[h+1:h+3]
        if (fail.labels or fail.last_op() != "JMP" or fail.code[-1].arg != "hcl_msg311"
                or fail.code[0].asm() != "CALL hcl_e311" or entry.labels != [b.code[-1].arg]
                or tuple(x.asm() for x in entry.code[:len(_ENTER_FRAME)]) != _ENTER_FRAME):
            continue
        item = accessor_body(blocks, h)
        if item and item.weight <= 184:
            leaves[b.labels[0]] = item
    return leaves


def inline_scalar_cfg(blocks, graph, procedures, stats, access):
    """Clone bounded, frame-free leaf CFGs. Keep the old stack-only fast path.

    The checked next frame is scratch only until the continuation. Since a
    candidate never calls or allocates, none of these slots can overlap a
    live frame or be scanned by the collector. This also handles arguments
    evaluated out of use order, multiple reads, assignments and early exits.
    """
    leaves = {}
    for name, item in procedures.items():
        if item.calls or item.weight > 96 or len(item.parts) > 10:
            continue
        h = item.head
        if len(item.parts) == 1:
            body = blocks[h+2].code[len(_ENTER_FRAME):-len(_LEAVE)]
            if scalar_body(body) is not None:
                continue
        # Limit expanded control flow to acyclic graphs.
        if any(graph.index[x.arg] <= i for i, code in item.parts.items()
               for x in code if x.op in ("JMP", "JZ")):
            continue
        leaves[name] = item
    if access:
        leaves.update(accessor_procedures(blocks))
    if not leaves:
        return blocks
    used = set(graph.index)
    used.update(x.arg for b in blocks for x in b.code if x.op in BRANCH)
    prefix = "ki14_"
    while any(s.startswith(prefix) for s in used):
        prefix += "x"
    budget = min(8192, max(0, 262143 - sum(len(b.code) for b in blocks)))
    out = []
    for b in blocks:
        if b.guard or b.metadata or not any(x.op == "CALL" and x.arg in leaves for x in b.code):
            out.append(b)
            continue
        labels, code = b.labels, []
        for x in b.code:
            item = leaves.get(x.arg) if x.op == "CALL" and x.pos.row else None
            if not item or item.weight+3+(6 if item.holds else 0) > budget:
                code.append(x)
                continue
            budget -= item.weight+3
            stats.cfg_inline += 1
            tag = prefix+str(stats.cfg_inline)+"_"
            resume = tag+"ret"
            failure = blocks[item.head+1]
            if not failure.labels:
                failure.labels.append(tag+"err")
            if item.holds:
                # On root-stack pressure, execute the unmodified call and let
                # its exact push sequence decide whether E0315 is necessary.
                code.extend((Inst("LOAD", K.ROOTS, x.pos),
                             Inst("LIT", K.ROOT_LIMIT+1-item.holds, x.pos),
                             Inst("LT", None, x.pos), Inst("JZ", tag+"slow", x.pos)))
                out.append(Block(labels, code))
                labels, code = [], []
                stats.access_inline += 1
                budget -= 6
            code.extend((Inst("LOAD", 0, x.pos), Inst("LIT", K.FRAME_LIMIT-K.FRAME_CELLS, x.pos),
                         Inst("LT", None, x.pos), Inst("JZ", failure.labels[0], x.pos)))
            out.append(Block(labels, code))
            for index in sorted(item.parts):
                clone = []
                src = item.parts[index]
                for k, inst in enumerate(src):
                    if inst.op == "LIT" and k and src[k-1].op == "LOAD" and src[k-1].arg == 0:
                        inst = Inst("LIT", K.FRAME_CELLS+inst.arg, inst.pos)
                    elif inst.op == "RET":
                        inst = Inst("JMP", resume, inst.pos)
                    elif inst.op in ("JZ", "JMP") and inst.arg != "hcl_msg302":
                        inst = Inst(inst.op, tag+inst.arg, inst.pos)
                    clone.append(inst)
                out.append(Block([tag+t for t in blocks[index].labels], clone))
            if item.holds:
                out.append(Block([tag+"slow"], [x]))
            labels, code = [resume], []
        if labels or code:
            out.append(Block(labels, code))
    return out


def compact_scalar_calls(blocks, graph, stats, access):
    """Keep the logical frame limit while removing unobservable root work.

    Tail calls link the next logical frame directly to this frame's parent.
    Their arguments already occupy the value stack in source order. A normal
    recursive subcall still creates its own return address and parent link.
    """
    procedures = scalar_procedures(blocks, graph)
    if not procedures and not access:
        return blocks
    used = set(graph.index)
    used.update(x.arg for b in blocks for x in b.code if x.op in BRANCH)
    pieces = {}
    for name, item in procedures.items():
        # Leave ordinary scalar leaves to the two inlining paths below.
        if not item.calls:
            continue
        h = item.head
        first = h+2
        target = f"kr14_enter_{h}"
        error = f"kr14_error_{h}"
        if target in used or error in used:
            continue
        stats.light_frames += 1
        is_tail = any(len(xs) >= 2 and xs[-1].op == "RET" and
                      xs[-2].op == "CALL" and xs[-2].arg == name for xs in item.parts.values())
        if is_tail:
            blocks[h+1].labels.append(error)
        else:
            # No tail links: caller fp is exactly one fixed stride below us.
            blocks[h].code = blocks[h].code[2:]
        for i, src in item.parts.items():
            code = list(src)
            if code and code[-1].op == "RET":
                end = code.pop()
                if code and code[-1].op == "CALL" and code[-1].arg == name:
                    site = code.pop().pos
                    stats.tail_edges += 1
                    code.extend([Inst("LOAD", 0, site), Inst("LIT", K.FRAME_CELLS, site),
                                 Inst("ADD", None, site), Inst("DUP", None, site),
                                 Inst("LIT", K.FRAME_LIMIT, site), Inst("LT", None, site),
                                 Inst("JZ", error, site)])
                    # Duplicate the new fp to write its link, then commit fp.
                    tail = [Inst("DUP", None, site), Inst("LOAD", 0, site),
                            Inst("GET", None, site), Inst("PUT", None, site),
                            Inst("STORE", 0, site), Inst("JMP", target, site)]
                    if i == first:
                        pieces[i] = [Block(blocks[i].labels, blocks[i].code[:4]),
                                     Block([target], code), Block([], tail)]
                    else:
                        pieces[i] = [Block(blocks[i].labels, code), Block([], tail)]
                    continue
                code.append(Inst("LOAD", 0, end.pos))
                if is_tail:
                    code.append(Inst("GET", None, end.pos))
                else:
                    code.extend((Inst("LIT", K.FRAME_CELLS, end.pos), Inst("SUB", None, end.pos)))
                code.extend((Inst("STORE", 0, end.pos), end))
            if i == first:
                # The first block has no incoming body edges (verified above).
                count = 4 if is_tail else 1
                prologue = blocks[i].code[:count]
                pieces[i] = [Block(blocks[i].labels, prologue), Block([target], code)]
            else:
                pieces[i] = [Block(blocks[i].labels, code)]
    # Expand leaves at their original call sites, including compacted bodies.
    if pieces:
        blocks = [b for i, old in enumerate(blocks) for b in pieces.get(i, (old,))]
        graph = Graph(blocks)
        procedures = scalar_procedures(blocks, graph)
    return inline_scalar_cfg(blocks, graph, procedures, stats, access)


def root_effect(code, j):
    """Overwrites the dirty bit, or leaves it unchanged (None)."""
    x = code[j]
    if x.op == "CALL":
        return x.arg not in ("gc_enter", "gc_reset")
    if x.op == "PUT" and not slot_write(code, j-5):
        return True
    if x.op == "STORE" and (x.arg in (0, 32) or x.arg >= K.FRAME_BASE):
        return True
    if x.op == "FREADN":
        return True
    return None


def clean_temporaries(blocks, graph, stats):
    """Forward may-analysis: could the temporary root stack have changed?

    Start dirty at each procedure entry. Clean means m[32] == m[fp+66].
    A loop back edge or a second predecessor may make a clean input dirty;
    solve to a fixed point before rewriting. Unknown calls and indirect
    writes are barriers. No allocation, KFC root or liveness test is moved.
    """
    dirty = {0}
    flow = []
    transfer = []
    for i, b in enumerate(blocks):
        state = None
        successors = []
        if any(name.startswith("@") for name in b.labels):
            dirty.add(i)
        for j, x in enumerate(b.code):
            effect = root_effect(b.code, j)
            if effect is not None:
                state = effect
            if x.op == "CALL" and x.arg in graph.index:
                dirty.add(graph.index[x.arg])
            elif x.op in ("JMP", "JZ") and x.arg in graph.index:
                successors.append(graph.index[x.arg])
        if b.last_op() not in STOPS and i+1 < len(blocks):
            successors.append(i+1)
        flow.append(successors)
        transfer.append(state)
    pending = [i for i in range(len(blocks)) if transfer[i] or (i in dirty and transfer[i] is None)]
    while pending:
        for dest in flow[pending.pop()]:
            if dest not in dirty:
                dirty.add(dest)
                if transfer[dest] is None:
                    pending.append(dest)
    for i,b in enumerate(blocks):
        if b.metadata or b.guard:
            continue
        state = i in dirty
        out = []
        for j,x in enumerate(b.code):
            if x.op == "CALL" and x.arg == "gc_reset" and not state:
                stats.clean_resets += 1
                continue
            effect = root_effect(b.code, j)
            if effect is not None:
                state = effect
            out.append(x)
        b.code = out


def local_forward(b, stats):
    """Within one block a slot can be read from a just-written scratch
    value, or from an unchanged top of stack. Keep the original store."""
    out = []
    for x in b.code:
        out.append(x)
        if x.op != "GET" or not x.pos.row:
            continue
        slot = slot_read(out, len(out)-4)
        if not slot:
            continue
        if slot_write(out, len(out)-10) == slot:
            source = Inst("LOAD", 1, x.pos)
        elif slot_read(out, len(out)-8) == slot:
            source = Inst("DUP", None, x.pos)
        else:
            continue
        out[-4:] = [source]
        stats.forwarded += 1
    b.code = out

def optimize(blocks, stats):
    graph = Graph(blocks)
    head = graph.index.get("gc_reset")
    reset = head is not None and [x.asm() for x in blocks[head].code] == [
        "LOAD 0", "LIT 66", "ADD", "GET", "STORE 32", "RET"]
    access = reset and known_access_helpers(blocks, graph)
    for b in blocks:
        if not b.metadata:
            simplify(b, stats, reset, graph.index)
    entry = graph.index.get("gc_enter")
    if (reset and entry is not None and blocks[0].guard
            and tuple(x.asm() for x in blocks[entry].code) == _ENTER
            and not any(b.last_op() in ("BEGIN", "END") for b in blocks)):
        blocks = compact_scalar_calls(blocks, graph, stats, access)
        graph = Graph(blocks)
        blocks = inline_leaves(blocks, graph, stats)
        graph = Graph(blocks)
        clean_temporaries(blocks, graph, stats)
        for b in blocks:
            if not b.guard and not b.metadata:
                local_forward(b, stats)
    live = graph.live()
    stats.dead = len(blocks) - len(live)
    kept = [b for i,b in enumerate(blocks) if i in live]
    # After pruning, eliminate a jump to the very next label. Do not change
    # signature jumps or the module's heap compatibility header.
    for i,b in enumerate(kept[:-1]):
        if not b.guard and b.last_op() == "JMP" and b.code[-1].arg in kept[i+1].labels:
            b.code.pop()
            stats.jumps += 1
    return kept


def emit(blocks):
    loc = GENERATED
    for b in blocks:
        for name in b.labels:
            yield f"LABEL {name}"
        for inst in b.code:
            pos = inst.pos
            if pos != loc:
                yield f"#@ {pos.row} {pos.col} {pos.name}"
                loc = pos
            yield inst.asm()
    if loc != GENERATED:
        yield "#@ 0 0 -"


def dump(blocks, enabled, before, after, unit):
    state = "optimized" if enabled else "unoptimized"
    yield f"Kun IR 0.31.0 {state} | {before} -> {after} instructions | {len(blocks)} blocks"
    if unit:
        yield "unit " + unit
    graph = Graph(blocks)
    pc = 0
    for i, b in enumerate(blocks):
        label = ", ".join(b.labels) if b.labels else "-"
        if b.metadata:
            edges = "link metadata"
        else:
            callees = [x.arg for x in b.code if x.op == "CALL"]
            targets = [x.arg for x in b.code if x.op in ("JZ", "JMP")]
            edges = " ".join(f"bb{graph.index[n]}" if n in graph.index else str(n) for n in targets)
            if b.last_op() not in STOPS and i+1 < len(blocks):
                edges += f" bb{i+1}"
            edges = edges.strip() or "exit"
            if callees:
                edges += " | calls " + ", ".join(dict.fromkeys(callees))
        yield f"bb{i} [{label}] -> {edges}"
        for inst in b.code:
            pos = inst.pos
            location = f"{pos.name} {pos.row}:{pos.col}" if pos.row else "-"
            yield f"  {pc:06d}  {inst.asm():<22} {location}"
            pc += 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stats", action="store_true", help="write the instruction count delta to stderr")
    parser.add_argument("--dump", action="store_true", help="show blocks, edges and source locations")
    parser.add_argument("--no-opt", action="store_true", help="inspect the unoptimized IR")
    parser.add_argument("--checked", action="store_true", help="input already contains overflow guards")
    parser.add_argument("--unit", help="display the compilation unit name in the listing")
    parser.add_argument("--listing", help="write a separate listing and still emit Feed to stdout")
    args = parser.parse_args()
    try:
        feed = sys.stdin.buffer.read().decode("utf-8")
        blocks = parse(feed)
        before = sum(len(b.code) for b in blocks)
        stats = Stats()
        if not args.no_opt:
            blocks = optimize(blocks, stats)
        after = sum(len(b.code) for b in blocks)
        if args.stats:
            print(f"Kun opt: {before} -> {after} instructions | {stats.summary()}", file=sys.stderr)
        if args.listing:
            with open(args.listing, "x", encoding="utf-8", newline="\n") as listing:
                for row in dump(blocks, not args.no_opt, before, after, args.unit):
                    print(row, file=listing)
        if args.dump:
            lines = dump(blocks, not args.no_opt, before, after, args.unit)
        elif args.no_opt:
            sys.stdout.buffer.write(feed.encode("utf-8"))
            return 0
        else:
            lines = emit(blocks)
        for line in lines:
            sys.stdout.buffer.write((line + "\n").encode("utf-8"))
        sys.stdout.buffer.flush()
        return 0
    except BrokenPipeError:
        # A direct --dump | head ... must not leave a second flush error.
        fd = os.open(os.devnull, os.O_WRONLY)
        os.dup2(fd, sys.stdout.fileno())
        os.close(fd)
        return 1
    except (ValueError, OSError) as exc:
        print(f"Kun opt: {exc}", file=sys.stderr)
        return 65


if __name__ == "__main__":
    raise SystemExit(main())
