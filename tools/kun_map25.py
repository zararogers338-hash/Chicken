"""Fuse guarded, pure read/modify/write on the same scalar-valued Kun map.

The original checked instruction sequence remains available on every miss.
The recognizer consumes only decoded CHV1 records and trusted helper tags.
"""
from __future__ import annotations
import os
import kfc_abi as K

# Signed add/sub/mul, unsigned add/sub/mul and xor. Checked uint arithmetic
# contains additional control flow and will not match these instruction spans.
OP = {62: 12, 63: 13, 64: 14, 21: 15, 22: 16, 23: 17, 61: 18}
RESET = [(17, 0), (16, K.SHADOW), (21, 0), (19, 0), (18, K.ROOTS), (31, 0)]


def root_helper(code, i):
    # gc_hold_heap, gc_drop and gc_push_temp in the generated KFC unit.
    # Other implementations of the temporary-root protocol stay unfused.
    return code[i : i + 21] == [
        (34, 0), (16, K.FIRST_BLOCK), (27, 0), (29, i+6), (35, 0), (31, 0),
        (17, K.ROOTS), (16, K.ROOT_LIMIT), (27, 0), (29, i+21), (18, K.HOLD), (17, K.ROOTS),
        (16, K.ROOT_BASE), (21, 0), (17, K.HOLD), (20, 0), (17, K.ROOTS), (16, 1),
        (21, 0), (18, K.ROOTS), (31, 0),
    ]


def local(code, i):
    # LOAD fp, LIT slot, ADD, GET. Slots 1..63 are user locals.
    if (i >= 0 and i + 4 <= len(code) and code[i] == (17, 0) and code[i+1][0] == 16
            and 1 <= code[i+1][1] <= 63 and code[i+2:i+4] == [(21, 0), (19, 0)]):
        return code[i+1][1]
    return None


def operand(code, i):
    if i < len(code) and code[i][0] == 16:
        return i+1, ("literal", code[i][1])
    index = local(code, i)
    if index is not None:
        return i+4, ("local", index)
    return i, None


def recognize(code, hints, get):
    # Two reads of the receiver and key followed by scalar default, get,
    # scalar operand, one arithmetic op, put, drop and gc_reset.
    first = get-1 if get and code[get-1][0] == 16 else get-4
    i = first-24
    if i < 0 or code[i:i+12] != code[i+12:i+24]:
        return
    q, key = local(code, i), local(code, i+6)
    if q is None or key is None or q == key:
        return
    if (code[i+4] != (34, 0) or code[i+5][0] != 30
            or code[i+4:i+6] != code[i+10:i+12] or not root_helper(code, code[i+5][1])):
        return
    end, fallback = operand(code, first)
    if end != get or fallback is None:
        return
    j, right = operand(code, get+1)
    if right is None or j+4 > len(code) or code[j][0] not in OP:
        return
    if code[j+1][0] != 30 or hints.get(code[j+1][1]) != "map_put":
        return
    if code[j+2] != (35, 0) or code[j+3][0] != 30:
        return
    reset = code[j+3][1]
    if code[reset:reset+len(RESET)] != RESET:
        return
    return i, (j+4, OP[code[j][0]], (("local", q), ("local", key), fallback, right))


def prepare(emitter):
    if "map_get" not in emitter.hints.values():
        return {}
    code = emitter.code
    # Tape instructions have implicit jumps not present in the target table.
    if emitter.flow.tape:
        return {}
    incoming = emitter.flow.incoming
    plans = {}
    previous_end = 0
    for pc,(opcode, arg) in enumerate(code):
        if opcode != 30 or emitter.hints.get(arg) != "map_get":
            continue
        found = recognize(code, emitter.hints, pc)
        if found is None:
            continue
        first, plan = found
        end = plan[0]
        if first < previous_end or any(index in incoming for index in range(first+1, end)):
            continue
        plans[first] = plan
        emitter.starts.update((first, end))
        previous_end = end
    return plans


def emit_update(emitter, i, plan):
    end, tag, operands = plan
    slow = f".Lmap_regular{i}"
    # The four holds are redundant only when no heap allocation or call can
    # occur, the reset is a no-op on entry, and all four roots would fit.
    # Use scratch cells above the live stack; nothing on it is consumed.
    if (emitter.b29 and emitter.gc_hints and getattr(emitter,"map_batch",False)
            and os.getenv("KUN_B29_MAP_GROW")!="off"):
        tag=48+tag-12
    emit = emitter.emit
    emit("cmp r13,65467", f"ja {slow}", "cmp DWORD PTR [r14],65504", f"ja {slow}",
         "mov rax,[rbp]", f"cmp rax,{K.FRAME_BASE}", f"jb {slow}",
         f"cmp rax,{K.CALL_LIMIT}", f"jae {slow}",
         f"mov rcx,[rbp+{K.offset(K.ROOTS)}]", f"cmp rcx,{K.ROOT_LIMIT-4}", f"ja {slow}",
         f"cmp rcx,[rbp+rax*8+{K.offset(K.SHADOW)}]", f"jne {slow}", "lea rsi,[rbx+r13*8]")
    for pos, (mode, value) in enumerate(operands):
        if mode == "local":
            emit(f"mov rcx,[rbp+rax*8+{8*value}]")
        else:
            emit(f"mov ecx,{value}")
        emit(f"mov [rsi+{pos*8}],rcx")
    emit("mov rdi,rbp", f"mov edx,{tag}",
         f"movsxd rax,DWORD PTR [r11+{K.COLLECTION_OFFSET}]", "add rax,r11",
         "sub rsp,16", "mov [rsp],r11", "call rax", "mov r11,[rsp]", "add rsp,16",
         "test eax,eax", f"jnz .Lp{end}", slow+":")
    emitter.stats["map_updates"] += 1
