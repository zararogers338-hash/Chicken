"""SSE2 prefixes for verified contiguous CHN3 loops.

kun_arrays271 has already checked the frame, layout, capacity and root stack.
Always leave 1..8 scalar iterations to publish the final scratch value and
index, and leave xmm2 (the List size to commit) and r10 (receiver) intact.
"""
import os
import kfc_abi as K

SIGNED = {62: "add", 63: "sub", 64: "imul"}
WRAP = {21: "add", 22: "sub", 23: "imul"}
REGS = ("rdi", "rdx", "rcx")


def affine(tokens, index):
    """Every intermediate must be affine in i, even before cancellation.

    Each product must have a loop-invariant factor. Reject expressions
    mixing checked signed arithmetic with wrapping arithmetic.
    """
    stack = []
    checked = wrapping = False
    for kind, v in tokens:
        if kind in ("slot", "literal"):
            stack.append(kind == "slot" and v == index)
        elif kind == "op" and len(stack) >= 2 and (v in SIGNED or v in WRAP):
            checked |= v in SIGNED
            wrapping |= v in WRAP
            b, a = stack.pop(), stack.pop()
            if v in (23, 64) and a and b:
                return False
            stack.append(a or b)
        else:
            return False
        if len(stack) > len(REGS):
            return False
    return len(stack) == 1 and not (checked and wrapping)


def fill(e, pc, index, tokens, scalar):
    put = e.emit

    def evaluate(counter):
        depth = 0
        for kind, v in tokens:
            if kind == "op":
                op = SIGNED.get(v) or WRAP[v]
                put(f"{op} {REGS[depth-2]},{REGS[depth-1]}")
                if v in SIGNED:
                    put(f"jo {scalar}")
                depth -= 1
            else:
                dst = REGS[depth]
                if kind == "literal":
                    put(f"mov {dst},{v}")
                elif v != index:
                    put(f"mov {dst},[rax+{8*v}]")
                else:
                    put(f"lea {dst},[{counter}]")
                depth += 1

    # Checking every subexpression at both endpoints proves that the
    # intermediate results throughout the interval are representable.
    # Failure restarts from the unchanged index before any store.
    if any(kind == "op" and op in SIGNED for kind, op in tokens):
        evaluate("r9-1")
    evaluate("r8")
    put("movq xmm0,rdi")
    evaluate("r8+1")
    # The next pair is two steps ahead of the previous pair. The *step*
    # itself is a modular difference, even for checked signed expressions.
    put("movq xmm1,rdi", "psubq xmm1,xmm0", "movq xmm3,rdi",
        "punpcklqdq xmm0,xmm3", "punpcklqdq xmm1,xmm1", "paddq xmm1,xmm1",
        "lea rcx,[r9-8]", f".Lb29_fill{pc}:")
    for delta in (0,16,32,48):
        put(f"movdqu [rsi+r8*8+{delta}],xmm0", "paddq xmm0,xmm1")
    put("add r8,8", "cmp r8,rcx", f"jb .Lb29_fill{pc}")


def reduce_prefix(e, pc, op, scalar):
    put = e.emit
    checked = op in (62,63)
    merge = "pxor" if op == 61 else "paddq"
    result = {21:"add",22:"sub",61:"xor",62:"add",63:"sub"}[op]
    if checked:
        # Up to 2^22 signed summands, magnitude <= 2^39. Starting in
        # [-2^62, 2^62) keeps even the worst intermediate inside int64.
        put(f"cmp rcx,{K.VM_CELLS}", f"ja {scalar}",
            "mov rdx,rdi", "sar rdx,62", "inc rdx", "cmp rdx,1",
            f"ja {scalar}", "pxor xmm3,xmm3")
    put("mov rcx,r8", "lea rdx,[r9-8]", "pxor xmm0,xmm0", "pxor xmm1,xmm1",
        f".Lb29_sum{pc}:")
    for j in range(4):
        put(f"movdqu xmm4,[rsi+rcx*8+{j*16}]", f"{merge} xmm{j%2},xmm4")
        if checked:
            # For each signed lane use x if nonnegative and ~x otherwise.
            # The upper bits of their OR prove the bound for every lane.
            put("pshufd xmm5,xmm4,245", "psrad xmm5,31", "pxor xmm5,xmm4",
                "por xmm3,xmm5")
    put("add rcx,8", "cmp rcx,rdx", f"jb .Lb29_sum{pc}")
    if checked:
        # No store, accumulator change or index advancement precedes this
        # test. Large inputs replay in the original order, including faults.
        put("pshufd xmm4,xmm3,78", "por xmm3,xmm4", "movq rdx,xmm3",
            "shr rdx,39", f"jnz {scalar}")
    put(f"{merge} xmm0,xmm1", "pshufd xmm4,xmm0,78", f"{merge} xmm0,xmm4",
        "movq rdx,xmm0", f"{result} rdi,rdx", "mov r8,rcx")


def prefix(emitter, pc, plan, scalar):
    if os.environ.get("KUN_B29_SIMD") == "off":
        return
    _, index, _, _, mode, _, op, tokens = plan
    if mode in ("push", "store"):
        if not affine(tokens, index):
            return
    elif mode not in ("get", "read") or op not in (21,22,61,62,63):
        return
    emitter.emit("mov rcx,r9", "sub rcx,r8", "cmp rcx,8", f"jbe {scalar}")
    if mode in ("push", "store"):
        fill(emitter, pc, index, tokens, scalar)
    else:
        reduce_prefix(emitter, pc, op, scalar)
    emitter.stats["b29_simd"] += 1
