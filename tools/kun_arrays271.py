"""Promote a proven, nonallocating prefix of a contiguous Kun loop.

Recognize CHV1 instructions, never source text. The slow path remains at
the loop header, including the original resize, bounds and source errors.
"""
from __future__ import annotations
import kfc_abi as K


from kun_map25 import local, root_helper, RESET

OPS = {21: "add", 22: "sub", 23: "imul", 61: "xor", 62: "add", 63: "sub", 64: "imul"}
STORE = [(18, 1), (17, 0)]
END = [(21, 0), (17, 1), (20, 0)]


def index_helper(code, h):
    # In this implementation hcl_index requires a live KFC block and a
    # length strictly inside the current heap. Only inline the success path.
    if h + 40 > len(code) or code[h+9][0] != 30:
        return False
    valid = code[h+9][1]
    if valid+20 > len(code) or code[valid+9][0] != 30:
        return False
    bit = code[valid+9][1]
    # ABI 4 carries a low-map fallback for older and bare CHV1 runtimes.
    bitmap = [(16,K.BITMAP)] if K.large_profile else [(16,3670016),(17,K.WIDE_OFFSET),(21,0)]
    return (code[h:h+40] == [
        (16,0), (18,14), (18,3), (34,0), (16,K.EMPTY_STRING), (26,0), (29,h+8),
        (28,h+11), (34,0), (30,valid), (29,h+36), (34,0), (19,0), (18,4),
        (18,15), (17,4), (17,K.FRONTIER), (17,15), (22,0), (27,0), (29,h+36),
        (17,15), (17,3), (17,4), (27,0), (29,h+38), (17,3), (21,0),
        (16,1), (21,0), (34,0), (17,K.FRONTIER), (27,0), (29,h+36), (16,0), (31,0),
        (16,1), (18,14), (16,1), (31,0)] and code[valid:valid+20] == [
        (34,0), (16,K.FIRST_BLOCK), (27,0), (29,valid+5), (28,valid+17), (34,0),
        (17,K.FRONTIER), (27,0), (29,valid+17), (30,bit), (17,K.BIT_ADDRESS), (19,0), (17,K.BIT_POWER),
        (24,0), (16,2), (25,0), (31,0), (35,0), (16,0), (31,0)]
        and code[bit:bit+14+len(bitmap)] == [
        (16,K.EMPTY_STRING), (22,0), (34,0), (16,64), (25,0), (16,K.POWERS), (21,0),
        (19,0), (18,K.BIT_POWER), (16,64), (24,0), *bitmap, (21,0), (18,K.BIT_ADDRESS), (31,0)])


def held(code, pc):
    slot = local(code, pc)
    if (slot and pc+6 <= len(code) and code[pc+4] == (34,0)
            and code[pc+5][0] == 30 and root_helper(code, code[pc+5][1])):
        return slot


def reset(code, pc):
    if pc >= len(code) or code[pc][0] != 30:
        return False
    h = code[pc][1]
    return code[h:h+len(RESET)] == RESET


def expression(code, pc, end, index, duplicate):
    # A side-effect-free postfix expression with at most three live values.
    depth = 0
    tokens = []
    while pc < end:
        op, arg = code[pc]
        slot = local(code, pc)
        if slot:
            tokens.append(("slot",slot))
            pc += 4
        elif op == 16:
            tokens.append(("literal",arg))
            pc += 1
        elif duplicate and not tokens and (op,arg) == (34,0):
            tokens.append(("slot",index))
            pc += 1
        elif op in OPS and depth >= 2:
            tokens.append(("op",op))
            depth -= 2
            pc += 1
        else:
            break
        depth += 1
        if depth > 3:
            return pc, None
    return pc, tokens if depth == 1 else None


def recognize(code, hints, edges, loop):
    if loop.other_length:
        return
    stop, index = loop.region.stop, loop.index
    end = loop.tail - 1
    if not reset(code, end):
        return
    j = loop.body
    limit = loop.bound
    size = limit.value if limit.kind == "len" else None
    kind = {"imm":"literal", "var":"slot", "len":"length"}[limit.kind]
    bound = ("inclusive" if limit.inclusive else kind, limit.value)
    acc = None
    receiver = held(code,j)
    if not receiver:
        acc = local(code,j)
        if not acc:
            return
        j += 4
        receiver = held(code,j)
    if not receiver or j+6 >= end or (size and size != receiver):
        return
    if (receiver == index or acc in (index,receiver)
            or (bound[0] in ("slot", "inclusive") and bound[1] in (acc,index))):
        return
    j += 6
    internal = None
    reduce_op = None
    tokens = []
    if acc:
        if local(code,j) != index:
            return
        j += 4
        mode = "get" if code[j][0] == 30 and hints.get(code[j][1]) == "get" else "read"
    elif code[end-1] == (35,0) and code[end-2][0] == 30 and hints.get(code[end-2][1]) == "push":
        mode = "push"
        j,tokens = expression(code,j,end-2,index,False)
        if j != end-2 or not tokens:
            return
        j += 2
    else:
        mode = "store"
        if local(code,j) != index:
            return
        j,tokens = expression(code,j+4,end,index,True)
        if not tokens or j >= end or code[j] != (18,5):
            return
        j += 1
    if mode in ("read","store"):
        if (j+2 >= end or code[j][0] != 30 or code[j+1][0] != 29
                or not index_helper(code,code[j][1])):
            return
        internal = code[j+1][1]
        if not j+2 <= internal < end:
            return
        j = internal
        if mode == "store":
            if code[j:j+2] != [(17,5),(20,0)]:
                return
            j += 2
        else:
            if code[j] != (19,0):
                return
            j += 1
    elif size:
        return
    elif mode == "get":
        j += 1
    if acc:
        if j >= end or code[j][0] not in OPS:
            return
        reduce_op = code[j][0]
        j += 1
        if code[j:j+6] != STORE + [(16,acc)] + END:
            return
        j += 6
    if j != end or not loop.edges_match(edges,{internal:1}):
        return
    return (stop+1, index, bound, receiver, mode, acc, reduce_op, tokens)


def emit_loop(emitter, pc, plan):
    end, index, bound, receiver, mode, acc, reduce_op, tokens = plan
    slow = f".Lseq_generic{pc}"
    body = f".Lseq_body{pc}"
    emit = emitter.emit

    def fp(slot):
        return f"[rax+{8*slot}]"

    def math(op, lhs, rhs):
        emit(f"{OPS[op]} {lhs},{rhs}")
        if op in (62,63,64):
            emit("jo .Lvm80")
            emitter.exits.add(80)

    # rax=frame, rsi=first element, r8=index, r9=end, r10=receiver.
    # The root stack must already be reset to the active frame's base.
    emit("cmp r13,65440", f"ja {slow}", "cmp DWORD PTR [r14],65504", f"ja {slow}",
         "mov rax,[rbp]", f"cmp rax,{K.FRAME_BASE}", f"jb {slow}",
         f"cmp rax,{K.CALL_LIMIT}", f"jae {slow}", "lea rax,[rbp+rax*8]",
         f"mov rcx,[rbp+{K.offset(K.ROOTS)}]", f"cmp rcx,{K.ROOT_LIMIT-1}", f"ja {slow}",
         f"cmp rcx,[rax+{K.offset(K.SHADOW)}]", f"jne {slow}", f"mov r8,{fp(index)}",
         "test r8,r8", f"js {slow}", f"mov r10,{fp(receiver)}",
         f"cmp r10,{K.FIRST_BLOCK}", f"jb {slow}", f"cmp r10,{K.VM_CELLS}", f"jae {slow}")
    # A bulk store of references must take the normal PUT path so it
    # participates in the same post-write barrier as individual stores.
    if emitter.kfc3 and mode == "store":
        emit("cmp QWORD PTR [rbp+r10*8-32],1", f"jne {slow}")
    if bound[0] == "literal":
        emit(f"mov r9d,{bound[1]}")
    elif bound[0] == "length":
        emit("mov r9,[rbp+r10*8]")
    else:
        emit(f"mov r9,{fp(bound[1])}")
    if bound[0] == "inclusive":
        emit("add r9,1", f"jo {slow}")
    # The proof includes the terminal test. A list may otherwise partially
    # execute with a signed limit larger than the proven interval.
    emit("cmp r9,r8", f"jle {slow}", "mov rcx,r9", "shr rcx,32", f"jnz {slow}")
    if mode in ("read","store"):
        # Same liveness bit and power-of-two table as gc_valid / kh_bit.
        emit("mov rsi,r10", f"mov rcx,[rbp+{K.offset(K.FRONTIER)}]", f"cmp rcx,{K.VM_CELLS}", f"ja {slow}",
             "sub rcx,r10", f"jbe {slow}", "mov rdx,[rbp+r10*8]",
             "cmp rdx,rcx", f"jae {slow}", "cmp r9,rdx", f"ja {slow}",
             f"lea rdi,[r10-{K.EMPTY_STRING}]", "mov rcx,rdi", "and ecx,63", "shr rdi,6",
             f"add rdi,{K.BITMAP}", "mov edx,1", "shl rdx,cl", f"cmp [rbp+rcx*8+{K.offset(K.POWERS)}],rdx",
             f"jne {slow}", "test [rbp+rdi*8],rdx", f"jz {slow}",
             f"mov [rbp+{K.offset(K.BIT_POWER)}],rdx", f"mov [rbp+{K.offset(K.BIT_ADDRESS)}],rdi", "mov QWORD PTR [rbp+112],0",
             "mov [rbp+120],r10", "mov rdx,[rbp+r10*8]", "mov [rbp+32],rdx",
             "lea rdx,[r9-1]", "mov [rbp+24],rdx")
    else:
        # Match the guarded List helper ABI, excluding even partial overlap
        # between the List record and its underlying data.
        emit("cmp r10,4194301", f"ja {slow}", "cmp QWORD PTR [rbp+r10*8],2",
             f"jne {slow}", "mov rsi,[rbp+r10*8+8]", f"cmp rsi,{K.FIRST_BLOCK}", f"jb {slow}",
             f"cmp rsi,{K.VM_CELLS}", f"jae {slow}", "mov rdx,[rbp+rsi*8]",
             f"mov ecx,{K.VM_CELLS}", "sub rcx,rsi", "cmp rdx,rcx", f"jae {slow}",
             "lea rcx,[r10+2]", "cmp rcx,rsi", "jb 1f", "lea rcx,[rsi+rdx]",
             "cmp rcx,r10", f"jae {slow}", "1:", "mov rdi,[rbp+r10*8+16]",
             "cmp rdi,rdx", f"ja {slow}")
        if emitter.kfc3 and mode == "push":
            emit("cmp QWORD PTR [rbp+rsi*8-32],1", f"jne {slow}")
        if mode == "get":
            emit("cmp r9,rdi", f"ja {slow}")
        else:
            if getattr(emitter,"alloc_fast",False):
                reserve_push(emitter,pc,slow)
            # Stop *before* a resize. The normal loop grows once, then
            # subsequent iterations can again use the contiguous fast path.
            emit("sub rdx,rdi", f"jz {slow}", f"mov ecx,{K.VM_CELLS}", "cmp r8,rcx",
                 f"ja {slow}", "add rdx,r8", "cmp r9,rdx", "cmova r9,rdx",
                 "sub rdi,r8", "add rsi,rdi", "add rdi,r9", "movq xmm2,rdi")
    emit(f"mov rcx,[rbp+{K.offset(K.ROOTS)}]", f"mov [rbp+rcx*8+{K.offset(K.ROOT_BASE)}],r10", f"mov [rbp+{K.offset(K.HOLD)}],r10",
         "lea rsi,[rbp+rsi*8+8]")
    if acc:
        emit(f"mov rdi,{fp(acc)}")
    if getattr(emitter, "b29", False):
        import b29_simd
        b29_simd.prefix(emitter, pc, plan, body)
    emit(body+":")
    if acc:
        math(reduce_op, "rdi","[rsi+r8*8]")
    else:
        regs = ("rdi","rdx","rcx")
        depth = 0
        for kind,v in tokens:
            if kind == "op":
                math(v,regs[depth-2],regs[depth-1])
                depth -= 1
            else:
                source = str(v) if kind == "literal" else "r8" if v == index else fp(v)
                emit(f"mov {regs[depth]},{source}")
                depth += 1
        emit("mov [rsi+r8*8],rdi")
    emit("inc r8", "cmp r8,r9", f"jb {body}", f"mov {fp(index)},r8", "mov [rbp+8],r8")
    if acc:
        emit(f"mov {fp(acc)},rdi")
    if mode == "store":
        emit("mov [rbp+40],rdi")
    if mode == "push":
        emit("movq rdi,xmm2", "mov [rbp+r10*8+16],rdi")
    else:
        emit(f"jmp .Lp{end}")
    emit(slow+":")
    emitter.stats["array_loops"] += 1

def reserve_push(e,pc,slow):
    """Reserve once for a verified side-effect-free scalar push interval."""
    put=e.emit
    done=f".Lreserve_skip{pc}"
    # Preserve the existing bounded prefix path on any rejection. A commit
    # changes only the backing store, so recheck the header with fresh data.
    save=("rax","rsi","rdi","rdx","r8","r9","r10","r11")
    put("mov rcx,r9","sub rcx,r8","add rcx,rdi","cmp rcx,rdx",f"jbe {done}",
        "sub rsp,80","mov [rsp],r10","sub rcx,rdi","mov [rsp+8],rcx")
    for i,reg in enumerate(save):
        put(f"mov [rsp+{16+8*i}],{reg}")
    put("mov rdi,rbp","mov rsi,rsp",f"mov edx,{91 if e.kfc3 else 90}",
        f"movsxd rax,DWORD PTR [r11+{K.COLLECTION_OFFSET}]","add rax,r11",
        "call rax","mov ecx,eax")
    for i,reg in enumerate(save):
        put(f"mov {reg},[rsp+{16+8*i}]")
    put("add rsp,80","test ecx,ecx",f"jnz .Lp{pc}",done+":")
    e.stats["list_alloc_sites"]+=1
