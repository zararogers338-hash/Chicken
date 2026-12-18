"""CHN3: register-allocated x86-64 for optimized Chicken bytecode.

The emitter sees only validated numeric CHV1 records. It generates relocatable
code in the .text section. No user strings, symbols or file paths enter the
assembler language. Slow paths use the very same runtime as the VM.
"""

from __future__ import annotations
import argparse
import hashlib
import os
from collections import Counter
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import kfc_abi as K
from kun_ir import induction
from b29_types import signed_range
import kun_map25


SLOTS = ("r8", "r9", "rsi", "rdi", "rcx", "r10")
HEAP = K.CORE_CELLS  # direct LOAD/STORE keep the original CHV1 limit
LIMIT = 65536
CAP = 262144
INT = {21: "add", 22: "sub", 23: "imul", 61: "xor", 62: "add", 63: "sub", 64: "imul"}
COMPARE = {26: "e", 27: "b", 67: "l"}
FLOAT = {69: "addsd", 70: "subsd", 71: "mulsd", 72: "divsd", 73: "setb", 74: "sete"}
BINARY = set(INT) | set(COMPARE) | set(FLOAT) | {24, 25, 65, 66}
EFFECTS = {
    **{op: (2, 1) for op in BINARY},
    16: (0, 1),
    17: (0, 1),
    18: (1, 0),
    19: (1, 1),
    20: (2, 0),
    29: (1, 0),
    34: (1, 2),
    35: (1, 0),
    76: (1, 1),
}
COLLECTION = {
    "len": (1, 1),
    "push": (2, 2),
    "get": (3, 2),
    "set": (4, 3),
    "pop": (5, 1),
    "probe": (6, 2),
    "equal": (7, 2),
    "map_get": (8, 3),
    "map_put": (9, 3),
    "map_has": (10, 2),
    "map_len": (11, 1),
    "map_insert": (28, 4),
    "json_parse": (32, 1),
    "json_valid": (33, 1),
    "json_get": (34, 3),
    "json_int": (35, 2),
    "json_at": (36, 3),
    "json_size": (37, 2),
    "json_kind": (38, 2),
    "json_key": (39, 3),
    "json_text": (40, 2),
    "json_select_int": (41, 2),
}


def read_program(data):
    if data[:4] != b"CHV1" or len(data) < 9 or len(data) > CAP * 5 + 4 or (len(data) - 4) % 5:
        raise ValueError("invalid CHV1 header or length")
    code = list(struct.iter_unpack("<BI", data[4:]))
    depth = 0
    for op, arg in code:
        if not (1 <= op <= 11 or (16 <= op <= 79 and op not in (38, 45, 46))):
            raise ValueError("invalid opcode")
        if (op in (28, 29, 30) and arg >= len(code)) or (op in (17, 18) and arg >= HEAP):
            raise ValueError("invalid address")
        if (op == 40 and arg > 1023) or (op >= 62 and arg):
            raise ValueError("invalid argument")
        if op == 7:
            depth += 1
        if op == 8:
            depth -= 1
        if depth < 0:
            raise ValueError("unbalanced loop")
    if depth:
        raise ValueError("unbalanced loop")
    return code


# Only the shipped implementations are interchangeable with native helpers.
# Any locally modified declaration or library falls back to its actual body.
JSON_ABI = {
    "json.body": "0a79c429e0032caae01794c42af4f2966e186f70182d0f7ef83f275177f34932",
    "json.types": "74fe842b77567cb0580ce84f243d5f580a8ed2c4fc02e2bd808cdd061ac158a3",
    "system-text.types": "f5a2ee920d262f1ab388c4890e7fc9894fd2c2fcb1bd890f8390b8572a3c03a9",
    "string.types": "fdc96e145b0b12fb46d610a6fc311befbf66f5dfe50e79dd7741c32c63690c6d",
    "string.body": "6596f0ad129fc7afde4ed2fd12b025491e988dffd4f9f9c6ab1c11dba83c1fb2",
}


def supports_json(decl):
    if "json_parse" not in decl or os.environ.get("KUN_JSON_BACKEND") == "reference":
        return False
    for file, expected in JSON_ABI.items():
        try:
            payload = (ROOT / "stdlib" / "hcl" / file).read_bytes()
        except OSError:
            return False
        if hashlib.sha256(payload).hexdigest() != expected or payload.decode("utf-8") not in decl:
            return False
    return True


def typed_calls(feed, hcl, code):
    """Identify reserved Kun container helpers in a single compiler unit.

    Raw core/HCL input and separately linked images intentionally do not use
    the name-based hints. Only operations on recognized private layouts can
    skip the original body; allocation, growth and errors still go through it.
    """
    if not feed or not hcl:
        return {}
    decl = hcl.read_text(encoding="utf8")
    fast_json = supports_json(decl)
    lists = set(
        re.findall(
            r"(?m)^\(struct (__g[0-9]+) \((?:ints|uints|floats|bools|bytes) __gdata\) \(int __gsize\)\)$",
            decl,
        )
    )
    maps = set(
        re.findall(
            r"(?m)^\(struct (__g[0-9]+) \(\w+ __gdata\) \(int __gsize\) \(strs __gkeys\) \(bytes __gtags\) \(int __gused\)\)$",
            decl,
        )
    )
    plain_maps = set(
        re.findall(
            r"(?m)^\(struct (__g[0-9]+) \((?:ints|uints|floats|bools|bytes) __gdata\) \(int __gsize\) \(strs __gkeys\) \(bytes __gtags\) \(int __gused\)\)$",
            decl,
        )
    )
    count = 0
    hints = {}
    in_fn = False
    for row in (feed if isinstance(feed, str) else feed.read_text(encoding="utf8")).splitlines():
        line = row.strip()
        if not line:
            continue
        if line.startswith("LABEL "):
            in_fn = bool(re.fullmatch(r"LABEL f[0-9]+", line))
            if line == "LABEL hcl_str_eq":
                hints[count] = "equal"
            continue
        if line.startswith("#"):
            if in_fn:
                if fast_json:
                    found = re.fullmatch(
                        r"#@ 11[0-9]{6} [0-9]+ (json_parse|json_get|json_int|json_valid|json_at|json_size|json_kind|json_key|json_text|json_select_int)", line
                    )
                    if found:
                        hints[count] = found[1]
                m = re.fullmatch(r"#@ [0-9]+ [0-9]+ (__g[0-9]+)_(\w+)", line)
                if m:
                    tag, kind = m.groups()
                    if (tag in lists and kind in ("len", "push", "get", "set", "pop")) or (
                        tag in maps and kind == "probe"
                    ):
                        hints[count] = kind
                    elif tag in plain_maps and kind in ("get", "put", "has", "len", "insert"):
                        hints[count] = "map_" + kind
            continue
        in_fn = False
        count += 1
    if count + 1 != len(code):
        return {}
    # Check the expected function prologue as well as the generated name.
    return {
        i: k
        for i, k in hints.items()
        if (k == "equal" and code[i : i + 4] == [(18, 21), (18, 20), (17, 20), (19, 0)])
        or (k != "equal" and code[i : i + 4] == [(17, 0), (18, 1), (17, 0), (16, 128)])
    }


def memory(offset):
    return "[rbx+r13*8%+d]" % (8 * offset)


def frame(index):
    return "[rbp+rax*8+%d]" % (index * 8)


class Emitter:
    def __init__(self, code, hints):
        self.code = code
        self.indirect_limit = HEAP
        self.hints = hints
        self.gc_hints = {}
        self.record_plans = {}
        self.raw16 = None
        self.pure18 = {}
        self.print16 = False
        self.dynamic16 = {}
        self.tag_switches = {}
        self.used16 = set()
        self.builtins14 = {}
        self.b29 = False
        self.map_batch = False
        self.map_index = False
        self.map_adapt = False
        self.policy_v12 = False
        self.json_quick = False
        self.json_retain = False
        self.feedback = False
        self.json_batch = False
        self.kfc3 = False
        self.small_json = False
        self.compact = {}
        self.json_arena = False
        self.json_shape = False
        self.json_simd = False
        self.public_stats = False
        self.alloc_fast = False
        self.json_arenas = {}
        self.packed_strings = {}
        self.safepoints = set()
        self.adaptive = False
        self.linked_kun = False
        self.kun_unit = False
        self.out = []
        self.labels = set()
        self.starts = {0}
        self.stats = Counter()
        self.guarded_entries = set()
        self.exits = {46, 84}
        for pc, (op, arg) in enumerate(code):
            if op in (28, 29, 30):
                self.starts.add(arg)
            if op in (7, 8, 28, 29, 30, 31, 37, 44) or op not in EFFECTS:
                self.starts.add(pc + 1)

    def emit(self, *lines):
        self.out.extend(lines)

    def mark(self, i):
        self.labels.add(i)
        self.emit(f".Lp{i}:")

    def floating(self, op, a, b):
        for reg, xmm in ((b, 1), (a, 0)):
            self.emit(
                f"mov rax,{reg}",
                "shr rax,52",
                "and eax,2047",
                "cmp eax,2047",
                "je .Lvm83",
                f"movq xmm{xmm},{reg}",
            )
        if op == 72:
            self.emit(f"mov rax,{b}", "add rax,rax", "jz .Lvm81")
        if op in (73, 74):
            self.emit("ucomisd xmm0,xmm1", FLOAT[op] + " al", f"movzx {a},al")
        else:
            self.emit(
                FLOAT[op] + " xmm0,xmm1",
                f"movq {a},xmm0",
                f"mov rax,{a}",
                "shr rax,52",
                "and eax,2047",
                "cmp eax,2047",
                "je .Lvm83",
            )
        self.exits.update((81, 83))
        self.stats["fp"] += 1

    def arithmetic(self, op, a, b):
        if op in INT:
            self.emit(f"{INT[op]} {a},{b}")
            if op in (62, 63, 64):
                self.emit("jo .Lvm80")
                self.exits.add(80)
        elif op in COMPARE:
            self.emit(f"cmp {a},{b}", f"set{COMPARE[op]} al", f"movzx {a},al")
        elif op in FLOAT:
            self.floating(op, a, b)
        else:
            signed = op in (65, 66)
            dest = "rdx" if op in (25, 66) else "rax"
            fault = (81 if op == 65 else 82) if signed else 46
            self.exits.add(fault)
            self.emit(f"test {b},{b}", f"jz .Lvm{fault}")
            if signed:
                self.exits.add(80)
                self.emit(
                    f"cmp {b},-1",
                    "jne 1f",
                    "mov rax,0x8000000000000000",
                    f"cmp {a},rax",
                    "je .Lvm80",
                    "1:",
                    f"mov rax,{a}",
                    "cqo",
                    f"idiv {b}",
                )
            else:
                self.emit(f"mov rax,{a}", "xor edx,edx", f"div {b}")
            self.emit(f"mov {a},{dest}")
        self.stats["typed"] += int(op >= 62)

    @staticmethod
    def card_offset(runtime):
        """Return the immutable dispatch-relative offset, never a guest pointer.

        kfc_abi.inc emits its layout signature immediately after the last
        signed 32-bit table entry. The CHN3 template and dispatch move
        together. Only the displacement is constant: bounds stay dynamic.
        """
        if os.getenv("KUN_KFC_BARRIER")=="legacy":
            return None
        marker=b"KUN25_CALLS"+K.MARKER
        pos=runtime.find(marker)
        start=pos-4-K.CARD_OFFSET
        if start<0 or runtime.count(marker)!=1 or K.GEN_MARKER not in runtime:
            return None
        delta=struct.unpack_from("<i",runtime,pos-4)[0]
        if not 0<delta<(1<<31)-16 or (start+delta)%64:
            return None
        return delta

    def barrier(self, dest, value):
        """CHN3 post-write barrier. RAX/RDX are available scratch registers."""
        if not self.kfc3 or self.public_stats or (isinstance(dest,int) and not K.FIRST_BLOCK<=dest<K.HEAP_END):
            return
        d=str(dest)
        if not isinstance(dest,int):
            self.emit(f"cmp {d},{K.FIRST_BLOCK}", "jb 8f")
        self.stats["barrier_sites"]+=1
        delta=getattr(self,"card_delta",None)
        if delta is not None:
            # Most stored values are older than the nursery. Check this
            # before testing the destination's age. An old object above an
            # interior nursery must still dirty its card. Keep exact masks
            # at collection time for integers that resemble heap pointers.
            # CHN3 stores run outside allocation transactions. Every
            # published young allocation increments SINCE_GC, and only
            # promotion or a full collection clears it. C providers can
            # store before publish, so they keep the full range check.
            self.emit(f"cmp {value},[r11+{delta}]", "jb 8f",
                      f"cmp {value},[r11+{delta+8}]", "jae 8f",
                      f"cmp QWORD PTR [rbp+{K.offset(K.SINCE_GC)}],0","je 8f",
                      f"cmp {value},{K.FIRST_BLOCK}", "jb 8f",
                      f"mov rdx,{d}", f"cmp rdx,{K.HEAP_END}", "jae 8f",
                      f"cmp rdx,[r11+{delta}]", "jb 9f",
                      f"cmp rdx,[r11+{delta+8}]", "jb 8f", "9:",
                      f"sub rdx,{K.EMPTY_STRING}", f"shr rdx,{K.CARD_SHIFT}",
                      f"bts QWORD PTR [r11+{delta+16}],rdx", "8:")
            self.stats["fast_barrier_sites"]+=1
            return
        # Preview 9 baseline and templates without a unique card descriptor.
        self.emit(f"cmp {value},{K.FIRST_BLOCK}", "jb 8f",
                  f"cmp {value},{K.HEAP_END}", "jae 8f",
                  f"movsxd rax,DWORD PTR [r11+{K.CARD_OFFSET}]", "add rax,r11",
                  f"mov rdx,{d}", f"cmp rdx,{K.HEAP_END}", "jae 8f",
                  "cmp rdx,[rax]", "jb 9f", "cmp rdx,[rax+8]", "jb 8f", "9:",
                  f"cmp {value},[rax]", "jb 8f", f"cmp {value},[rax+8]", "jae 8f",
                  f"sub rdx,{K.EMPTY_STRING}", f"shr rdx,{K.CARD_SHIFT}",
                  "bts QWORD PTR [rax+16],rdx", "8:")

    def segment(self, i):
        # Stack slots defined and used within a straight-line region live in
        # six scratch registers. A join, call or effect flushes only live slots.
        code = self.code
        numeric_fault = False
        need = high = level = 0
        j = i
        while j < len(code) and (i == j or j not in self.starts) and code[j][0] in EFFECTS:
            op = code[j][0]
            take, give = EFFECTS[op]
            required = max(need, take - level)
            next_level = level - take + give
            peak = max(high, next_level)
            if required + peak > len(SLOTS) or j - i >= 192:
                break
            # A later stack fault must not preempt a signed overflow,
            # division diagnostic or invalid floating-point result.
            if op in FLOAT and required > need and j > i:
                break
            if numeric_fault and (required > need or peak > high):
                break
            numeric_fault |= op in (62, 63, 64, 65, 66) or op in FLOAT
            need, high, level = required, peak, next_level
            j += 1
            if op == 29:
                break
        assert j > i
        if need:
            # Floating helpers check the right input before fetching the left.
            # On underflow let the runtime preserve that diagnostic order.
            fault = code[i][0] if code[i][0] in FLOAT else 46
            self.exits.add(fault)
            self.emit(f"cmp r13,{need}", f"jb .Lvm{fault}")
        if high:
            self.emit(f"cmp r13,{LIMIT - high}", "ja .Lvm46")
        for k in range(need):
            self.emit(f"mov {SLOTS[k]},{memory(k - need)}")
        sp = need
        cond = None
        for op, arg in code[i:j]:
            if op in BINARY:
                self.arithmetic(op, SLOTS[sp - 2], SLOTS[sp - 1])
                sp -= 1
            elif op in (16, 17):
                v = SLOTS[sp]
                self.emit(f"mov {v},{arg}" if op == 16 else f"mov {v},[rbp+{arg * 8}]")
                sp += 1
            elif op == 18:
                sp -= 1
                self.emit(f"mov [rbp+{arg * 8}],{SLOTS[sp]}")
                self.barrier(arg,SLOTS[sp])
            elif op in (19, 20):
                if op == 20:
                    sp -= 1
                ptr = SLOTS[sp - 1]
                self.emit(f"cmp {ptr},{self.indirect_limit}", "jae .Lvm46")
                if op == 19:
                    self.emit(f"mov {ptr},[rbp+{ptr}*8]")
                else:
                    self.emit(f"mov [rbp+{ptr}*8],{SLOTS[sp]}")
                    self.barrier(ptr,SLOTS[sp])
                    sp -= 1
            elif op == 34:
                self.emit(f"mov {SLOTS[sp]},{SLOTS[sp - 1]}")
                sp += 1
            elif op == 35:
                sp -= 1
            elif op == 29:
                sp -= 1
                cond = (SLOTS[sp], arg)
            elif op == 76:
                v = SLOTS[sp - 1]
                self.emit(f"cvtsi2sd xmm0,{v}", f"movq {v},xmm0")
        assert sp == need + level
        for k in range(sp):
            self.emit(f"mov {memory(k - need)},{SLOTS[k]}")
        if level:
            self.emit(f"add r13,{level}")
        if cond:
            self.emit(f"test {cond[0]},{cond[0]}", f"jz .Lp{cond[1]}")
        self.stats["groups"] += 1
        self.stats["register_ops"] += j - i
        return j

    def loop_pattern(self, start, stop, ir=None):
        """Accept pure single-exit loops and model the original stack peak.

        Apart from frame locals the sole write is to scratch cell 1. A frame
        test from an inlined function is invariant: if it might fail branch
        to the unmodified code before performing any work.
        """
        code = self.code
        if stop - start > 160 or start >= stop:
            return
        slots = set()
        actions = []
        level = peak = live = 0
        fence = K.FRAME_LIMIT
        conditional = False
        i = start
        if ir:
            # Project only the scalar body into SSA. Keep the original PC
            # range and account for the larger checked header's stack peak.
            slots.add(ir.index)
            actions = [("read",ir.index), ("imm",ir.bound.value), ("math",67), ("exit",0)]
            conditional = True
            i, stop = ir.body, ir.tail
            live, peak = 2, 8
        while i < stop:
            op, arg = code[i]
            if ((op, arg) == (17, 0) and i + 4 <= stop
                    and code[i+1][0] == 16 and code[i+2] == (21, 0)
                    and code[i+3] == (19, 0)):
                index = code[i+1][1]
                if not 1 <= index <= 63:
                    return
                slots.add(index)
                actions.append(("read", index))
                peak = max(peak, level + 2)
                level += 1
                i += 4
            elif ((op, arg) == (18, 1) and conditional and level
                  and i + 6 <= stop and code[i+1] == (17, 0) and code[i+2][0] == 16
                  and code[i+3:i+6] == [(21, 0), (17, 1), (20, 0)]):
                index = code[i+2][1]
                if not 1 <= index <= 63:
                    return
                slots.add(index)
                actions.append(("write", index))
                level -= 1
                peak = max(peak, level + 2)
                i += 6
            elif ((op, arg) == (17, 0) and i + 4 <= stop
                  and code[i+1][0] == 16 and K.FRAME_BASE < code[i+1][1] <= K.FRAME_LIMIT
                  and code[i+2] == (27, 0) and code[i+3][0] == 29):
                fence = min(fence, code[i+1][1])
                peak = max(peak, level + 2)
                i += 4
            elif (op == 16 and i + 7 <= stop
                  and code[i+1:i+5] == [(16, 65536), (23, 0), (16, 65536), (23, 0)]
                  and code[i+5][0] == 16 and code[i+6] == (21, 0)):
                # Unsigned shift-by-32 and add, used to build Float64 bits.
                peak = max(peak, level + 2)
                actions.append(("imm", (arg << 32) | code[i+5][1]))
                level += 1
                i += 7
            elif op == 16:
                level += 1
                actions.append(("imm", arg))
                i += 1
            elif op == 34 and level:
                level += 1
                actions.append(("dup", 0))
                i += 1
            elif op == 76 and level:
                actions.append(("itof", 0))
                i += 1
            elif op in BINARY and level >= 2:
                level -= 1
                actions.append(("math", op))
                i += 1
            elif op == 29 and arg == stop + 1 and not conditional and level == 1:
                conditional = True
                level = 0
                actions.append(("exit", 0))
                i += 1
            else:
                return
            live = max(live, level)
            peak = max(peak, level)
        if ir:
            if i != stop or level:
                return
            actions.extend([("read",ir.index), ("imm",1), ("math",62), ("write",ir.index)])
        if self.b29 and slots and conditional and not level and len(slots) + live > len(SLOTS):
            import b29_ssa
            actions, live = b29_ssa.compress(actions, live, len(SLOTS)-len(slots), self.stats)
        if not slots or not conditional or level or len(slots) + live > len(SLOTS):
            return
        return dict(zip(sorted(slots), SLOTS)), actions, peak, fence

    induction = staticmethod(induction)

    ranges = staticmethod(signed_range)

    def quotient(self, opcode, a, b, upper, divisor):
        """Exact truncation of 0 <= a <= upper by a known positive u32.

        Let 2**k > upper*d. Multiplying by ceil(2**k/d) then shifting
        introduces less than 1/d quotient error and thus never rounds up.
        Guard both factors and the product before using the low word.
        """
        if divisor & (divisor - 1) == 0:
            if opcode == 65:
                self.emit(f"shr {a},{divisor.bit_length()-1}")
            elif divisor < 1 << 31:
                self.emit(f"and {a},{divisor-1}")
            else:
                self.emit(f"mov {b},{divisor-1}", f"and {a},{b}")
        else:
            shift = (upper*divisor).bit_length()
            factor = ((1 << shift) + divisor - 1) // divisor
            if factor >= 1 << 32 or upper*factor >= 1 << 64:
                # An uneven divisor can require a 33-bit multiplier.
                self.arithmetic(opcode, a, b)
                return
            self.emit(f"mov rax,{factor}", f"imul rax,{a}", f"shr rax,{shift}")
            if opcode == 65:
                self.emit(f"mov {a},rax")
            else:
                self.emit(f"imul rax,{b}", f"sub {a},rax")
        self.stats["constant_div"] += 1

    def exact_pairs(self,i,ctr,bound,body,fp,regs):
        """Two-lane sum of scaled consecutive integers for exact dyadic terms.

        Require initial +0.0, a finite positive normal scale and a dyadic
        numerator bound for *every* subset of terms. Otherwise retain the
        normal ordered path and its intermediate overflow checks.
        """
        if not 4 <= bound < 1 << 31 or len(body) not in (5,7):
            return
        acc=body[0][1]
        if (body[0][0]!='read' or acc not in fp or
                body[1:3]!=[('read',ctr),('itof',0)] or
                body[-2:]!=[('math',69),('write',acc)]):
            return
        bits=0x3ff0000000000000
        if len(body)==7:
            if body[3][0]!='imm' or body[4]!=('math',71):
                return
            bits=body[3][1]
        if not 0x0010000000000000 <= bits < 0x7ff0000000000000:
            return
        scale=struct.unpack('<d',struct.pack('<Q',bits))[0]
        numerator,_=scale.as_integer_ratio()
        if numerator*(bound-1)*bound//2 > 1 << 53:
            return
        reg=regs[ctr]
        ordered=f".Lordered{i}"
        self.emit(f"movq rax,{fp[acc]}","test rax,rax",f"jnz {ordered}",
                  f"mov rax,{reg}",f"lea rdx,[{reg}+1]","shl rdx,32","or rax,rdx",
                  "movq xmm4,rax","mov rax,8589934594","movq xmm5,rax",
                  f"mov rax,{bits}","movq xmm6,rax","unpcklpd xmm6,xmm6",
                  "pxor xmm0,xmm0",f".Lpair{i}:",f"cmp {reg},{bound-1}",
                  f"jae .Lfinish_pair{i}", "cvtdq2pd xmm1,xmm4", "paddd xmm4,xmm5",
                  "mulpd xmm1,xmm6","addpd xmm0,xmm1",f"add {reg},2",f"jmp .Lpair{i}",
                  f".Lfinish_pair{i}:", "movapd xmm1,xmm0", "unpckhpd xmm1,xmm1",
                  "addsd xmm0,xmm1",f"cmp {reg},{bound}",f"je .Lpair_done{i}",
                  f"cvtsi2sd xmm1,{reg}","mulsd xmm1,xmm6","addsd xmm0,xmm1",f"inc {reg}",
                  f".Lpair_done{i}:", f"movapd {fp[acc]},xmm0",f"mov [rbp+8],{reg}",
                  f"jmp .Lexit{i}",ordered+":")
        self.stats["exact_pairs"]+=1

    def loop(self, i, stop, pattern):
        regs, actions, peak, fence = pattern
        slow = f".Lgeneric{i}"
        self.emit(
            f"cmp r13,{LIMIT - peak}",
            f"ja {slow}",
            "mov rax,[rbp]",
            f"cmp rax,{K.FRAME_BASE}",
            f"jb {slow}",
            f"cmp rax,{fence}",
            f"jae {slow}",
        )
        for n, reg in regs.items():
            self.emit(f"mov {reg},{frame(n)}")
        induction = self.induction(actions)
        if i in self.guarded_entries and not induction:
            raise ValueError("missing original induction guard")
        if induction:
            counter, bound = induction
            self.emit(f"test {regs[counter]},{regs[counter]}", f"js {slow}")
            if i in self.guarded_entries:
                # The original test may overflow for a skipped iteration or a
                # start beyond the limit. Re-enter the unmodified CHV1 test.
                self.emit(f"mov edx,{bound}", f"cmp {regs[counter]},rdx", f"jae {slow}")
        # Keep checked Float64 updates in XMM registers across iterations.
        # Any slot not proven to receive only finite FP results remains a word.
        fp = {}
        if any(kind == "math" and op in FLOAT for kind, op in actions):
            for slot, reg in regs.items():
                writers = [j for j, action in enumerate(actions) if action == ("write", slot)]
                if writers and all(actions[j-1][0] == "itof" or
                                   (actions[j-1][0] == "math" and actions[j-1][1] in (69,70,71,72))
                                   for j in writers):
                    # A single FP reduction may use its live register as
                    # stack temporary zero. No other read can observe it.
                    body = actions[4:-4] if induction else []
                    reuse = (len(body) >= 2 and body[0] == ("read", slot)
                             and body[-1] == ("write", slot) and len(writers) == 1
                             and body.count(("read", slot)) == 1)
                    fp[slot] = "xmm2" if reuse else f"xmm{8+len(fp)}"
                    self.emit(f"mov rax,{reg}", "shr rax,52", "and eax,2047",
                              "cmp eax,2047", f"je {slow}", f"movq {fp[slot]},{reg}")
        if induction:
            # Emit up to four original iterations in-order. Guard the final
            # partial group; never speculate any arithmetic on the last lap.
            ctr = regs[counter]
            self.emit(f"mov edx,{bound}", f"cmp {ctr},rdx", f"jae .Lexit{i}")
            body = actions[4:-4]
            self.exact_pairs(i,counter,bound,body,fp,regs)
            if 4 <= bound < (1 << 31) and len(body) <= 24:
                self.emit(f".Lgroup{i}:", f"cmp {ctr},{bound-4}", f"ja .Ltail{i}")
                for delta in range(4):
                    self.loop_body(regs, fp, body, i, induction, delta)
                self.emit(f"add {ctr},4", f"jmp .Lgroup{i}", f".Ltail{i}:",
                          f"cmp {ctr},{bound}", f"je .Ldone{i}")
                self.stats["unrolled"] += 1
            self.emit(f".Lloop{i}:")
            self.loop_body(regs, fp, body, i, induction, 0)
            # A nonnegative counter below a u32 bound cannot overflow int64.
            self.emit(f"inc {ctr}", f"mov edx,{bound}", f"cmp {ctr},rdx", f"jb .Lloop{i}",
                      f".Ldone{i}:", f"mov [rbp+8],{ctr}")
            self.stats["range_ops"] += 1
        else:
            self.emit(f".Lloop{i}:")
            self.loop_body(regs, fp, actions, i, None, 0)
            self.emit(f"jmp .Lloop{i}")
        self.emit(f".Lexit{i}:", "mov rax,[rbp]")
        for n, reg in regs.items():
            if n in fp:
                self.emit(f"movq {frame(n)},{fp[n]}")
            else:
                self.emit(f"mov {frame(n)},{reg}")
        self.emit(f"jmp .Lp{stop+1}", slow+":")
        self.stats["loops"] += 1
        self.stats["promoted"] += len(regs)

    def loop_body(self, regs, fp, actions, i, induction, delta):
        scratch = SLOTS[len(regs):]
        values = []
        # Each virtual slot is held either in its ordinary word register or
        # in its corresponding XMM temporary. Convert bitwise at mixed uses.
        floats = set()

        def word(k):
            if k in floats:
                self.emit(f"movq {scratch[k]},xmm{k+2}")
                floats.remove(k)
            return scratch[k]

        def real(k):
            if k not in floats:
                self.emit(f"movq xmm{k+2},{scratch[k]}")
                floats.add(k)
            return f"xmm{k+2}"

        for pos, (kind, n) in enumerate(actions):
            sp = len(values)
            if kind == "read":
                interval = None
                if induction and n == induction[0]:
                    interval = (0, induction[1]-1)
                    self.emit(f"lea {scratch[sp]},[{regs[n]}+{delta}]")
                elif n in fp:
                    if fp[n] != f"xmm{sp+2}":
                        self.emit(f"movapd xmm{sp+2},{fp[n]}")
                    floats.add(sp)
                else:
                    self.emit(f"mov {scratch[sp]},{regs[n]}")
                values.append((interval, n in fp))
            elif kind == "write":
                if n in fp:
                    source = real(sp-1)
                    if source != fp[n]:
                        self.emit(f"movapd {fp[n]},{source}")
                else:
                    self.emit(f"mov {regs[n]},{word(sp-1)}")
                # In a counted loop the last store always writes the final
                # counter to cell 1. No accepted body can read that cell.
                if not induction:
                    self.emit(f"mov [rbp+8],{word(sp-1)}")
                floats.discard(sp-1)
                values.pop()
            elif kind == "dup":
                self.emit(f"mov {scratch[sp]},{word(sp-1)}")
                values.append(values[-1])
            elif kind == "itof":
                v = word(sp-1)
                self.emit(f"pxor xmm{sp+1},xmm{sp+1}", f"cvtsi2sd xmm{sp+1},{v}")
                floats.add(sp-1)
                values[-1] = (None, True)
            elif kind == "math":
                right, fr = values.pop()
                left, fl = values.pop()
                result = self.ranges(n, left, right)
                if n in (69,70,71) and fl and fr:
                    a,b = real(sp-2), real(sp-1)
                    self.emit(f"{FLOAT[n]} {a},{b}")
                    # Multiplication by a finite constant with |x| <= 1
                    # cannot overflow or produce a NaN from a finite input.
                    if n != 71 or not any(v and v[0] == v[1] and
                            (v[0] & ((1 << 63) - 1)) <= 0x3ff0000000000000 for v in (left, right)):
                        self.emit(f"movq rax,{a}", "shr rax,52", "and eax,2047",
                                  "cmp eax,2047", "je .Lvm83")
                        self.exits.add(83)
                    self.stats["fp"] += 1
                else:
                    a,b = word(sp-2), word(sp-1)
                    if result:
                        self.emit(f"{INT[n]} {a},{b}")
                        self.stats["range_ops"] += 1
                    elif (n in (65, 66) and left and 0 <= left[0] <= left[1] < 1 << 32
                          and right and 1 <= right[0] == right[1] < 1 << 32):
                        self.quotient(n, a, b, left[1], right[0])
                    elif n in COMPARE and actions[pos+1][0] == "exit":
                        self.emit(f"cmp {a},{b}")
                    else:
                        self.arithmetic(n, a, b)
                floats.discard(sp-1)
                values.append((result, n in (69,70,71,72)))
            elif kind == "exit":
                prev, op = actions[pos-1]
                if prev == "math" and op in COMPARE:
                    self.emit(f"jn{COMPARE[op]} .Lexit{i}")
                else:
                    v = word(sp-1)
                    self.emit(f"test {v},{v}", f"jz .Lexit{i}")
                floats.discard(sp-1)
                values.pop()
            else:
                self.emit(f"mov {scratch[sp]},{n}")
                signed = n if n < 1 << 63 else n-(1 << 64)
                values.append(((signed, signed), n >> 52 & 2047 != 2047))
        assert not values and not floats

    def invoke(self, pc, target):
        # The old CALL/RET limit remains 65536. Native continuation addresses
        # live in a separate checked table, never on the process call stack.
        if target in self.pure18 and target not in self.dynamic16:
            import b29_tier
            b29_tier.emit_direct(self,pc,target)
        if target in self.dynamic16:
            import b29_dispatch
            b29_dispatch.emit_call(self,pc,target)
        if target in self.record_plans:
            import b29_records
            b29_records.emit(self, pc, target)
        if target in self.builtins14:
            import b29_builtins
            b29_builtins.emit(self,pc,self.builtins14[target])
        if target in self.gc_hints:
            import kun_gc271
            kun_gc271.emit(self, pc, self.gc_hints[target])
        if target in self.hints:
            kind = self.hints[target]
            tag, argc = COLLECTION[kind]
            if pc in self.compact:
                tag = self.compact[pc]
                self.stats["compact_parse" if tag==46 else "compact_reads"] += 1
                if self.small_json and tag in (46,48):
                    if tag==46:
                        self.stats["small_json_sites"]+=1
                    tag=52 if tag==46 else 53
                    if tag==52 and pc in self.json_arenas:
                        tag=self.json_arenas[pc]
                        self.stats['json_arena_sites']+=1
                    if (tag&255) in (52,54) and (self.json_shape or self.json_simd):
                        flags=int(self.json_shape)+2*int(self.json_simd)
                        if self.json_quick or self.json_retain:
                            arena=(tag&255)==54
                            flags+=4*int(self.json_quick)+8*int(self.json_retain)
                            tag=(tag&~255)+(112 if arena else 96)+flags
                            self.stats['json_quick_sites']+=int(self.json_quick)
                            self.stats['json_retain_sites']+=int(self.json_retain and not arena)
                        else:
                            tag=(tag&~255)+(57 if (tag&255)==54 else 54)+flags
                        self.stats['json_shape_sites']+=int(self.json_shape)
                        self.stats['json_simd_sites']+=int(self.json_simd)
            if tag == 32 and self.b29 and self.json_batch:
                tag = 45
                self.stats["json_batch_sites"] += 1
            if (kind == "map_put" and self.b29 and self.gc_hints and self.map_batch
                    and os.environ.get("KUN_B29_MAP_GROW") != "off"):
                tag = 27
                self.stats["map_grow_sites"] += 1
            slow = f".Lslow{pc}"
            self.emit(
                f"cmp r13,{argc}",
                f"jb {slow}",
                *([] if 47<=tag<=50 or tag==53 else [
                    "cmp r13,65472", f"ja {slow}",
                    "cmp DWORD PTR [r14],65504", f"ja {slow}"]),
                "mov rdi,rbp",
                f"lea rsi,{memory(-argc)}",
                f"mov edx,{tag}",
                f"movsxd rax,DWORD PTR [r11+{K.JSON_OFFSET if tag >= 32 else K.COLLECTION_OFFSET}]",
                "add rax,r11",
                f"jz {slow}",
                "sub rsp,16",
                "mov [rsp],r11",
                "call rax",
                "mov r11,[rsp]",
                "add rsp,16",
                # A missing or nonnumeric child uses the canonical Err
                # constructor. json_int first tests id < 0; it never reads
                # the private document layout on that arm.
                *(["cmp eax,2", "jne 7f", "mov QWORD PTR [rbx+r13*8-8],-1",
                   f"jmp {slow}", "7:"] if tag==53 else []),
                "test eax,eax",
                f"jz {slow}",
            )
            if argc > 1:
                self.emit(f"sub r13,{argc - 1}")
            self.emit(f"jmp .Lp{pc + 1}", slow + ":")
            self.stats["json_sites" if tag >= 32 else "container_sites"] += 1
        self.emit(
            "mov eax,DWORD PTR [r14]",
            f"cmp eax,{LIMIT}",
            "jae .Lvm46",
            f"lea rdx,[rip+.Lp{pc + 1}]",
            "mov [r14+rax*8+8],rdx",
            "inc DWORD PTR [r14]",
            f"jmp .Lp{target}",
        )

    def compile(self):
        code = self.code
        n = len(code)
        import b29_plan
        plans, updates = b29_plan.prepare(self)
        if self.raw16 is not None:
            import b29_dispatch
            b29_dispatch.prepare(self,self.raw16)
            if getattr(self,"ic_mode","off")=="auto":
                import b29_tier
                b29_tier.prepare_direct(self,self.raw16)
        if self.builtins14 and getattr(getattr(self,"flow",None),"tape",True):self.builtins14={}
        output16={}
        if self.print16:
            import b29_output
            output16=b29_output.prepare(self)
        nests,extra_text={},[]
        if getattr(self,'numeric_ready',False):
            import b29_nest_backend
            nests,extra_text=b29_nest_backend.prepare(self,plans)
        if self.packed_strings:
            import b29_strings
            b29_strings.prepare(self,plans)
        literals = {}
        if self.compact and os.getenv("KUN_JSON_KEYS")!="off":
            import b29_json
            literals=b29_json.constant_keys(self)
        i = 0
        while i < n:
            self.mark(i)
            if i in output16:
                b29_output.emit(self,i,output16[i])
            if i in self.tag_switches:
                b29_dispatch.emit_switch(self,i)
            if i in nests:
                b29_nest_backend.emit(self,i,nests[i])
            if i in self.packed_strings:
                b29_strings.emit(self,i,self.packed_strings[i])
            if i in literals:
                b29_json.emit_key(self,i,literals[i])
            if i in plans:
                b29_plan.emit(self,plans[i])
            if i in updates:
                kun_map25.emit_update(self,i,updates[i])
            op, arg = code[i]
            if op in EFFECTS:
                i = self.segment(i)
                continue
            if op == 28:
                # A failed region is replayed exactly once. Its own backedge
                # stays on the original path until we leave that invocation.
                label = (".Lnumretry" if nests.get(arg)==i+1 and arg in getattr(self,'nest_restart',())
                         else ".Lnumslow" if nests.get(arg)==i+1 else ".Lp")
                self.emit(f"jmp {label}{arg}")
            elif op == 30:
                self.invoke(i, arg)
            elif op == 31:
                self.emit(
                    "mov eax,DWORD PTR [r14]",
                    "test eax,eax",
                    "jz .Lvm46",
                    "dec eax",
                    "mov DWORD PTR [r14],eax",
                    "jmp QWORD PTR [r14+rax*8+8]",
                )
            else:
                # Runtime I/O, tape operations and checked conversions resume
                # at a verified PC. r10 carries the encoded immediate.
                self.emit(f"mov r14d,{i + 1}", f"mov r10d,{arg}", f"jmp .Lvm{op}")
                self.exits.add(op)
            i += 1
        self.mark(n)
        self.emit("jmp .Lvm84")
        for op in sorted(self.exits):
            self.emit(f".Lvm{op}:", f"movsxd rax,DWORD PTR [r11+{4 * op}]", "add rax,r11", "jmp rax")
        if self.used16:
            b29_dispatch.finish(self)
        # Only a segment entry can be resumed. Interior PCs cannot be targets.
        head = [".intel_syntax noprefix", ".section .text", ".Lbase:"]
        head.extend(
            f".long .Lp{i}-.Lbase" if i in self.labels else ".long .Lvm46-.Lbase" for i in range(n)
        )
        return "\n".join(head + self.out + extra_text) + "\n"


def assemble(source):
    with tempfile.TemporaryDirectory(prefix="kun-as-") as temp:
        d = Path(temp)
        obj = d / "blocks.o"
        raw = d / "blocks.bin"
        subprocess.run(["as", "--64", "-o", obj, "-"], input=source.encode("ascii"), check=True)
        subprocess.run(["objcopy", "-O", "binary", "--only-section=.text", obj, raw], check=True)
        return raw.read_bytes()


def package(runtime, data, body):
    # The original CHN2 executable integrity check also covers the PC table.
    helper = ROOT / "bin/kun-feed25"
    if (
        len(data) + len(body) >= 16384
        and os.access(helper, os.X_OK)
        and os.environ.get("KUN_REFERENCE") != "1"
    ):
        blob = data + body
        checksum = subprocess.run(
            [helper, "--checksum"], input=blob, capture_output=True, check=True
        ).stdout
        if len(checksum) != 8:
            raise ValueError("incomplete CHN3 digest")
        return runtime + blob + struct.pack("<II", len(data), len(body)) + checksum + b"CHN3"
    digest = 0xCBF29CE484222325
    for part in (data, body):
        for word in part:
            digest = ((digest ^ word) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return runtime + data + body + struct.pack("<IIQ4s", len(data), len(body), digest, b"CHN3")


def split_inline(args,original):
    """Keep the original type check and recheck the scalarized HCL.
    Speculation never changes the authoritative input on failure."""
    if not args.kun:return original
    text=args.kun.read_text(encoding="utf8")
    if not re.search(r"(?m)^#[0-9]{1,6}:[^\n]*\nnew$",text):return original
    from kun_sroa import scalarize
    stats={}
    try:
        candidate,counts=scalarize(text,stats)
        if candidate:
            check=subprocess.run([ROOT/'bin'/args.split_high],input=candidate.encode('utf8'),
                                 capture_output=True,check=False)
            if not check.returncode:
                if args.stats:
                    print('Kun SROA: records=%d fields=%d reads=%d'%counts,
                          *(f'{k}={v}' for k,v in stats.items()),file=sys.stderr)
                return check.stdout.decode("utf8")+(ROOT/"view/aviary.feed").read_text(encoding="utf8")
    except (ValueError,IndexError,RecursionError):
        pass
    if args.stats:print('Kun SROA: records=0 fields=0 reads=0',file=sys.stderr)
    return original

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", type=Path)
    parser.add_argument("input", type=Path)
    parser.add_argument("--feed", type=Path)
    parser.add_argument("--kfc-source", type=Path)
    parser.add_argument("--kun", type=Path)
    parser.add_argument("--stats", action="store_true")
    parser.add_argument("--b29", action="store_true")
    parser.add_argument("--linked-kun", action="store_true")
    parser.add_argument("--assembly", action="store_true")
    parser.add_argument("--from-feed", action="store_true")
    parser.add_argument("--split-high",choices=("kun-high","kun-high-checked"))
    args = parser.parse_args()
    if args.from_feed:
        # Reuse this interpreter for the same IR pass as kun ir. Never
        # assemble caller-supplied strings as x86 operands.
        import kun_opt

        raw_feed = args.input.read_text(encoding="utf8")
        if args.split_high:
            raw_feed=split_inline(args,raw_feed)
        if args.b29 and os.getenv("KUN_FEED_SNAPSHOT")!="off":
            raw_feed=kun_opt.ParsedFeed(raw_feed)
        blocks = kun_opt.parse(raw_feed)
        before = sum(len(b.code) for b in blocks)
        detail = kun_opt.Stats()
        blocks = kun_opt.optimize(blocks, detail)
        after = sum(len(b.code) for b in blocks)
        args.feed = "\n".join(kun_opt.emit(blocks)) + "\n"
        p = subprocess.run(
            [ROOT / "bin/kun-feed25"], input=args.feed.encode(), capture_output=True, check=False
        )
        if p.returncode:
            return 75
        data = p.stdout
        if args.stats:
            print(f"Kun opt: {before} -> {after} instructions | {detail.summary()}", file=sys.stderr)
    else:
        data = args.input.read_bytes()
        # For a separately assembled, single Kun unit recover the very
        # same source graph only when the normal Feed assembler proves
        # byte-for-byte equality. Keep canonical CHV1 as the input image.
        # The ordinary --from-feed pipeline does not enter this branch.
        if (args.b29 and args.kun and args.feed and args.kfc_source and
                (ROOT/'bin/kun-feed25').is_file()):
            import kun_opt
            candidate=args.feed.read_text(encoding='utf8')
            verified=subprocess.run([ROOT/'bin/kun-feed25'],input=candidate.encode(),
                                    capture_output=True,check=False)
            if not verified.returncode and verified.stdout==data:
                raw_feed=args.kfc_source.read_text(encoding='utf8')
                args.feed=candidate
                blocks=kun_opt.parse(candidate)
                args.from_feed=True
    code = read_program(data)
    runtime = args.runtime.read_bytes()
    # Use wide indirect addressing only when both the VM and entry
    # header agree. An old template must never index beyond 4M cells.
    unit_header = (len(code)>=6 and code[:4]==[(16,K.FRAME_BASE),(18,0),(16,K.FIRST_BLOCK),(18,K.FRONTIER)]
                   and code[4][0]==28 and code[5]==(16,K.UNIT_MAGIC))
    layout_known = K.supported(runtime) and unit_header
    hints = typed_calls(args.feed, args.kun, code) if layout_known else {}
    if b"KUN25_CALLS" not in runtime:
        hints = {k: v for k, v in hints.items() if not v.startswith("json_")}
    emitter = Emitter(code, hints)
    if unit_header and K.WIDE_MARKER in runtime:
        emitter.indirect_limit = K.VM_CELLS
    emitter.map_batch = b"KUN296_MAP_BATCH_V1" in runtime
    emitter.map_index = bool(b"KUN2910_MAP_INDEX_V1" in runtime and os.getenv("KUN_MAP_BACKEND")!="legacy")
    if args.from_feed:
        emitter.graph = kun_opt.Graph(blocks)
    emitter.b29 = args.b29
    emitter.numeric_ready = bool(args.from_feed and args.b29 and args.kun and layout_known and
                                 K.NUMERIC_MARKER in runtime and b"KUN2917_TIERS_V1" in runtime and b"KUN2918_LAYOUT_V1" in runtime and b"KUN2916_DYNAMIC_V1" in runtime and os.getenv("KUN_B29_NUMERIC")!="off" and
                                 all((ROOT/'tools'/file).is_file() for file in
                                     ('b29_nest_backend.py','b29_nest_ir.py','b29_nest_codegen.py',
                                      'b29_nest_decode.py','b29_schedule.py','b29_nest_leaf.py')))
    emitter.kun_unit = bool(args.kun and args.feed and layout_known)
    if (args.from_feed or args.kfc_source) and emitter.kun_unit and (ROOT / "tools" / "kun_gc271.py").is_file():
        import kun_gc271
        if not args.from_feed:
            # The four-glyph assembler driver retains high.feed before
            # simplification and core.feed after dead-block removal.
            raw_feed = args.kfc_source.read_text(encoding="utf8")
            args.feed = args.feed.read_text(encoding="utf8")
        emitter.gc_hints = kun_gc271.identify(raw_feed, args.feed, runtime)
    if (args.from_feed and args.b29 and args.kun and emitter.gc_hints and
            (ROOT/'tools/b29_builtins.py').is_file()):
        import b29_builtins
        emitter.builtins14=b29_builtins.identify(emitter,args.feed,args.kun.read_text(encoding='utf8'),runtime)
    if args.b29 and args.linked_kun and not args.from_feed and not emitter.kun_unit:
        import b29_linked
        emitter.linked_kun = True
        emitter.gc_hints = b29_linked.identify(code, runtime)
        emitter.kun_unit = bool(emitter.gc_hints)
        emitter.stats['linked_helpers'] = len(emitter.gc_hints)
    requested = os.getenv("KUN_KFC3","auto")
    # The schedule is a whole-unit decision. Never switch on the first
    # counter read: an earlier collection would already be observable.
    safe_policy = False
    exact = True
    if args.b29 and emitter.gc_hints and args.kun and not emitter.linked_kun:
        try:
            from kun_sroa import parse as parse_hcl, OBSERVERS
            roots,groups=parse_hcl(args.kun.read_text(encoding="utf8"))
            if roots and roots[0].head=="typed":
                heads={g.head for g in groups}
                public={"blocks","cells","peak","arena","swept","cycles","autos","live","freed"}
                exact=bool(heads & (public | {"extern","export","lib"}))
                safe_policy=not bool(heads & (OBSERVERS-{"gcstep","kfc"}))
        except (ValueError,ImportError,RecursionError):
            pass
    current=K.FEEDBACK_MARKER in runtime and K.MOVE_MARKER in runtime
    emitter.public_stats=bool(exact and args.b29 and emitter.gc_hints)
    emitter.kfc3 = bool(args.b29 and emitter.gc_hints and K.GEN_MARKER in runtime
                        and (not exact or K.PUBLIC_MARKER in runtime)
                        and (requested=="1" or (requested=="auto" and current and safe_policy)))
    emitter.alloc_fast=bool(safe_policy and not exact and b"KUN2911_ALLOC_V1" in runtime
                            and os.getenv("KUN_ALLOC_FAST")!="off")
    if args.from_feed and args.b29 and args.kun and emitter.alloc_fast:
        import b29_records
        b29_records.prepare(emitter, raw_feed, runtime)
    if (args.b29 and args.kun and not emitter.linked_kun and emitter.gc_hints
            and K.MOVE_MARKER in runtime):
        emitter.adaptive=emitter.kfc3 and not exact and os.getenv("KUN_KFC_ADAPT")!="off"
        emitter.feedback=emitter.adaptive and safe_policy and os.getenv("KUN_KFC_ADAPT")!="legacy"
        if os.getenv("KUN_KFC_COMPACT")!="off":
            # Only typed user code, never the allocator's own scratch-state
            # routines or a linked unit with no exact source positions.
            import kun_opt
            graph=emitter.graph if args.from_feed else kun_opt.Graph(kun_opt.parse(args.feed))
            source=graph.sources()
            if len(source)+1==len(code):
                emitter.safepoints={i for i,pos in enumerate(source)
                    if 0<pos.row<1000000 and code[i][0]==30 and
                    emitter.gc_hints.get(code[i][1]) in ("gc_alloc","gc_resize")}
    emitter.policy_v12=bool(emitter.feedback and K.POLICY_MARKER in runtime
                                and os.getenv("KUN_KFC_POLICY")!="legacy")
    emitter.map_adapt=bool(emitter.map_index and b"KUN2912_MAP_ADAPT_V1" in runtime
                           and os.getenv("KUN_MAP_ADAPT")!="off")
    emitter.card_delta = emitter.card_offset(runtime) if emitter.kfc3 else None
    emitter.small_json = bool(b"KUN298_SMALL_V1" in runtime and os.getenv("KUN_JSON_SMALL")!="off")
    emitter.json_arena = bool(emitter.small_json and b"KUN299_JSON_ARENA_V1" in runtime
                              and os.getenv("KUN_JSON_ARENA")!="off")
    emitter.json_shape=bool(emitter.small_json and b"KUN2911_SHAPES_V1" in runtime
                            and os.getenv("KUN_JSON_SHAPES")!="off")
    emitter.json_simd=bool(emitter.small_json and b"KUN2911_SIMD_V1" in runtime
                           and os.getenv("KUN_JSON_SIMD")!="off")
    emitter.json_quick=bool(emitter.json_shape and b"KUN2912_QUICK_V1" in runtime
                            and os.getenv("KUN_JSON_QUICK")!="off")
    emitter.json_retain=bool(emitter.json_shape and b"KUN2912_RETAIN_V1" in runtime
                             and os.getenv("KUN_JSON_RETAIN")!="off")
    emitter.json_batch = bool((not emitter.kfc3 or emitter.public_stats) and emitter.gc_hints and b"KUN296_JSON" in runtime
                              and os.getenv("KUN_JSON_BATCH")!="off")
    if not (emitter.b29 and emitter.map_batch and emitter.gc_hints):
        emitter.hints = {k:v for k,v in emitter.hints.items() if v!="map_insert"}
    if (args.b29 and emitter.gc_hints and args.kun and not emitter.linked_kun
            and b"KUN297_COMPACT_V1" in runtime and "json_parse" in emitter.hints.values()
            and os.getenv("KUN_JSON_COMPACT")!="off" and os.getenv("KUN_JSON_BATCH")!="off"):
        import b29_json
        feed = args.feed if isinstance(args.feed,str) else args.feed.read_text(encoding="utf8")
        emitter.compact = b29_json.analyze(emitter,args.kun.read_text(encoding="utf8"),feed)
    if (args.b29 and emitter.gc_hints and args.kun and not emitter.linked_kun
            and b"KUN299_STRINGS_V1" in runtime and os.getenv("KUN_STRING_COMPACT")!="off"):
        import b29_strings
        feed = args.feed if isinstance(args.feed,str) else args.feed.read_text(encoding="utf8")
        emitter.packed_strings=b29_strings.analyze(emitter,args.kun.read_text(encoding="utf8"),feed)
    if (args.from_feed and args.b29 and args.kun and emitter.gc_hints and
            all((ROOT/'tools'/name).is_file() for name in ('b29_dispatch.py','b29_records.py'))):
        emitter.raw16=raw_feed
    emitter.print16=bool(args.from_feed and args.b29 and args.kun and emitter.gc_hints and
                         b'KUN2916_PRINT_V1' in runtime and (ROOT/'tools/b29_output.py').is_file())
    if emitter.raw16 is not None and (ROOT/'tools/b29_tier.py').is_file():
        import b29_tier
        b29_tier.enable(emitter,runtime)
    asm = emitter.compile()
    if args.assembly:
        sys.stdout.write(asm)
        return
    binary = assemble(asm)
    if len(binary) > CAP * 128 or len(binary) <= 4 * len(code):
        raise ValueError("native code outside CHN3 size limits")
    if args.stats:
        s = emitter.stats
        print(
            f"Kun native: CHN3 {len(code)} records, {len(binary)} bytes; "
            f"groups={s['groups']} register_ops={s['register_ops']} typed={s['typed']} "
            f"fp={s['fp']} promoted_loops={s['loops']} promoted_locals={s['promoted']} "
            f"exact_pairs={s['exact_pairs']} "
            f"key_loops={s['key_loops']} filter_loops={s['filter_loops']} "
            f"gc_sites={s['gc_calls']} "
            f"collection_sites={s['container_sites']} map_updates={s['map_updates']} json_sites={s['json_sites']} array_loops={s['array_loops']} range_ops={s['range_ops']} constant_div={s['constant_div']}",
            file=sys.stderr,
        )
        if args.b29:
            print(
                f"B-29 CHN3: ssa_loops={s['ssa_loops']} ssa_values={s['ssa_values']} "
                f"ssa_reused={s['ssa_reused']} b29_simd={s['b29_simd']} "
                f"register_ops={s['register_ops']} exact_pairs={s['exact_pairs']} "
                f"stream_loops={s['stream_loops']} divrem_pairs={s['divrem_pairs']} "
                f"reciprocal_sites={s['reciprocal_sites']} linked_helpers={s['linked_helpers']} "
                f"equiv_loops={s['equiv_loops']} branch_sites={s['branch_sites']} "
                f"value_loops={s['value_loops']} value_saved={s['value_saved']} cursor_loops={s['cursor_loops']} "
                f"spilled_locals={s['spilled_locals']} multi_arrays={s['multi_arrays']} ir_loops={s['ir_loops']} ir_plans={s['ir_plans']} "
                f"typed_loops={s['typed_loops']} ssa_phi={s['ssa_phi']} typed_folds={s['typed_folds']} "
                f"typed_copies={s['typed_copies']} typed_constants={s['typed_constants']} window_loops={s['window_loops']} "
                f"memory_versions={s['memory_versions']} memory_accesses={s['memory_accesses']} "
                f"forwarded_loads={s['forwarded_loads']} read_only_loops={s['read_only_loops']} "
                f"predicated_updates={s['predicated_updates']} dynamic_maps={s['dynamic_maps']} map_grow_sites={s['map_grow_sites']} rehash_loops={s['rehash_loops']} "
                f"json_batch_sites={s['json_batch_sites']} egraph_loops={s['egraph_loops']} egraph_nodes={s['egraph_nodes']} "
                f"egraph_unions={s['egraph_unions']} egraph_saved={s['egraph_saved']} "
                f"compact_parse={s['compact_parse']} compact_reads={s['compact_reads']} "
                f"json_arena_sites={s['json_arena_sites']} packed_strings={s['packed_strings']} "
                f"packed_bytes={s['packed_bytes']} packed_reads={s['packed_reads']} "
                f"compaction_sites={s['compaction_sites']} adaptive={int(emitter.adaptive)} "
                f"small_json_sites={s['small_json_sites']} barrier_sites={s['barrier_sites']} "
                f"fast_barrier_sites={s['fast_barrier_sites']} map_index_sites={s['map_index_sites']} "
                f"json_fused_reads={s['json_fused_reads']} "
                f"feedback={int(emitter.feedback)} public_stats={int(emitter.public_stats)} "
                f"text_values={s['text_values']} rx_values={s['rx_values']} decimal_values={s['decimal_values']} json_minify={s['json_minify']} "
                f"inlined_accessors={s['inlined_accessors']} direct_accessors={s['direct_accessors']} elided_backups={s['elided_backups']} "
                f"tiny_bump_sites={s['tiny_bump_sites']} print_groups={s['print_groups']} print_fragments={s['print_fragments']} "
                f"ic_sites={s['ic_sites']} jit_candidates={s['jit_candidates']} tiered_regions={s['tiered_regions']} "
                f"bursts={s['bursts']} bit_scans={s['bit_scans']} copy_windows={s['copy_windows']} fast_dispatches={s['fast_dispatches']} "
                f"hot_array_sites={s['hot_array_sites']} hot_array_functions={s['hot_array_functions']} hot_record_sites={s['hot_record_sites']} "
                f"scheduler_sites={s['scheduler_sites']} http_sites={s['http_sites']} "
                f"scoped_record_sites={s['scoped_record_sites']} lean_chain_sites={s['lean_chain_sites']} "
                f"adaptive_logs={s['adaptive_logs']} integer_regions={s['integer_regions']} layout_sites={s['layout_sites']} "
                f"jit_extended={s['jit_extended']} jit_direct={s['jit_direct']} "
                f"dispatch_sites={s['dispatch_sites']} dispatch_arms={s['dispatch_arms']} dispatch_tables={s['dispatch_tables']} "
                f"ordered_reductions={s['ordered_reductions']} effect_exits={s['effect_exits']} guarded_calls={s['guarded_calls']} workspace_regions={s['workspace_regions']} "
                f"native_bits={s['native_bits']} text_blocks={s['text_blocks']} regex_copies={s['regex_copies']} packed_buffers={s['packed_buffers']} "
                f"kept_reciprocal={s['kept_reciprocal']} scalar_regions={s['scalar_regions']} dynamic_loops={s['dynamic_loops']} strided_loops={s['strided_loops']} "
                f"short_circuits={s['short_circuits']} bit_ops={s['bit_ops']} "
                f"num_regions={s['num_regions']} pinned_fp={s['pinned_fp']} fission={s['fission']} nest_loops={s['nest_loops']} nest_depth={s['nest_depth']} "
                f"nest_phi={s['nest_phi']} nest_defs={s['nest_defs']} range_hoists={s['range_hoists']} "
                f"checked_indices={s['checked_indices']} tiled={s['tiled']} interchanged={s['interchanged']} "
                f"fp_ops={s['fp_ops']} fp_locals={s['fp_locals']} num_bytes={s['num_bytes']} "
                f"num_versions={s['num_versions']} ymm_fp={s['ymm_fp']} zmm_fp={s['zmm_fp']} "
                f"policy_v12={int(emitter.policy_v12)} map_adapt_sites={s['map_adapt_sites']} "
                f"json_quick_sites={s['json_quick_sites']} json_retain_sites={s['json_retain_sites']} "
                f"json_shape_sites={s['json_shape_sites']} json_simd_sites={s['json_simd_sites']} "
                f"record_factory_sites={s['record_factory_sites']} record_read_sites={s['record_read_sites']} "
                f"record_batch_max={s['record_batch_max']} "
                f"list_alloc_sites={s['list_alloc_sites']} record_alloc_sites={s['record_alloc_sites']} "
                f"compact_literals={s['compact_literals']} kfc3_sites={s['kfc3_sites']} kfc={'3.0' if emitter.kfc3 else '2.0'}",
                file=sys.stderr,
            )
    elif args.b29:
        s = emitter.stats
        print(f"B-29 codegen: local SSA loops={s['ssa_loops']}, "
              f"reused values={s['ssa_reused']}, SSE2 array loops={s['b29_simd']}, "
              f"array recurrence loops={s['stream_loops']}, div/rem pairs={s['divrem_pairs']}, "
              f"equivalent loops={s['equiv_loops']}, branch sites={s['branch_sites']}, "
              f"linked helpers={s['linked_helpers']}, numeric regions={s['num_regions']}, KFC {'3.0' if emitter.kfc3 else '2.0'}", file=sys.stderr)
    sys.stdout.buffer.write(package(runtime, data, binary))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print("Kun native:", error, file=sys.stderr)
        sys.exit(65)
