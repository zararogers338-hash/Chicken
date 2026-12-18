"""CHN3 fast calls for the shipped Kun KFC implementation only.

Identify the actual unoptimized library (including all mark and sweep
helpers). Generated code retains every original target as a slow path.
"""
import hashlib
import os
import kfc_abi as K

ABI = "e69eaa441b43865177405033a8738e7df6ba72b8d517451fe1b4ec53f2e801fd"
if K.large_profile:
    ABI = "f50301052dd2d3b1190f859adfbbfa961b24d02bc021fcfca1244c99c2af283c"
OPS = {"gc_alloc": (K.ALLOC, 4, 1), "gc_resize": (K.RESIZE, 2, 1), "gc_sweep": (K.SWEEP, 0, 0)}
GEN_OPS = {"gc_alloc": K.GEN_ALLOC, "gc_resize": K.GEN_RESIZE, "gc_sweep": K.GEN_SWEEP}
INLINE = {"gc_hold_heap", "gc_reset", "gc_local", "gc_enter", "hcl_index"}


def identify(raw, optimized, runtime):
    if os.environ.get("KUN_GC_BACKEND") == "reference" or not K.supported(runtime):
        return {}
    first = raw.find("LABEL gc_enter\n")
    end = raw.find("LABEL gc_post\n", first)
    if first < 0 or end <= first or hashlib.sha256(raw[first:end].encode()).hexdigest() != ABI:
        return {}
    pc, hints = 0, {}
    for line in optimized.splitlines():
        if line.startswith("LABEL "):
            name = line[6:]
            if name in OPS or name in INLINE:
                hints[pc] = name
        elif line and not line.startswith("#"):
            pc += 1
    # The index helper is emitted outside the heap library. Verify both
    # checks and the exact error exits separately.
    start = raw.find("LABEL hcl_index\n")
    end = raw.find("LABEL hcl_errnum\n", start)
    if start < 0 or end <= start or hashlib.sha256(raw[start:end].encode()).hexdigest() != INDEX_ABI:
        hints = {k: v for k, v in hints.items() if v != "hcl_index"}
    return hints


INDEX_ABI = "c661205819c31a9bfdf67719bf9c1f608aac9a832393c8ce78425ceb4ec49149"


def emit(e, pc, kind):
    if kind=="gc_reset" and pc in getattr(e,"hot_tails",{}):
        import b29_chain
        b29_chain.emit(e,pc,None)
    slow, done = f".Lgc_regular{pc}", f".Lp{pc+1}"
    put = e.emit
    e.stats["gc_calls"] += 1
    put("cmp DWORD PTR [r14],65528", f"ja {slow}", "cmp r13,65520", f"ja {slow}")
    if kind in OPS:
        tag, argc, results = OPS[kind]
        if getattr(e, "kfc3", False):
            tag = GEN_OPS[kind]
            if getattr(e,"public_stats",False):
                tag |= K.GEN_PUBLIC
            if e.adaptive:
                tag |= K.GEN_ADAPT
                if getattr(e,"feedback",False):
                    tag |= K.GEN_FEEDBACK
                    if getattr(e,"policy_v12",False):
                        tag |= K.GEN_POLICY
                        if getattr(e,"gc_wide16",False):
                            tag |= 16384
            if os.getenv("KUN_KFC3_TRACE") == "1":
                tag += K.GEN_TRACE
            e.stats["kfc3_sites"] += 1
        if argc:
            put(f"cmp r13,{argc}", f"jb {slow}")
        if kind=="gc_alloc" and getattr(e,"alloc_fast",False):
            plan=simple_record(e,pc)
            if plan: emit_record(e,pc,plan)
            elif (getattr(e,"gc_wide16",False) and e.kfc3 and e.policy_v12
                  and e.card_delta is not None and os.getenv("KUN_BUMP16")!="off"
                  and e.code[pc-3:pc]==[(16,1),(16,0),(16,0)]):
                tiny_bump(e,pc,done)
        put(f"mov edx,{tag}")
        if argc and pc in e.safepoints:
            # CHN3 is stack based across calls. Only the known, typed
            # allocator arguments may remain on the entire operand stack.
            put(f"cmp r13,{argc}", "jne 1f", f"or edx,{K.GEN_SAFE}", "1:")
            e.stats["compaction_sites"]+=1
        put("mov rdi,rbp", f"lea rsi,[rbx+r13*8-{8*argc}]",
            f"movsxd rax,DWORD PTR [r11+{K.KFC_OFFSET}]", "add rax,r11",
            "sub rsp,16", "mov [rsp],r11", "call rax", "mov r11,[rsp]", "add rsp,16",
            "test eax,eax", f"jz {slow}")
        if argc > results:
            put(f"sub r13,{argc-results}")
    elif kind == "gc_hold_heap":
        put("test r13,r13", f"jz {slow}", "mov rax,[rbx+r13*8-8]",
            f"cmp rax,{K.FIRST_BLOCK}", f"jb .Ldrop{pc}", f"mov rcx,[rbp+{K.offset(K.ROOTS)}]",
            f"cmp rcx,{K.ROOT_LIMIT}", f"jae {slow}", f"mov [rbp+{K.offset(K.HOLD)}],rax",
            f"mov [rbp+rcx*8+{K.offset(K.ROOT_BASE)}],rax", "inc rcx", f"mov [rbp+{K.offset(K.ROOTS)}],rcx",
            f".Ldrop{pc}:", "dec r13")
    elif kind == "hcl_index":
        # Successful call leaves address then zero on the stack. Retain
        # hcl_index's scratch slots, including the bitmap power and pointer.
        put("cmp r13,2", f"jb {slow}", "mov rax,[rbx+r13*8-16]",
            f"cmp rax,{K.FIRST_BLOCK}", f"jb {slow}", f"cmp rax,{K.HEAP_END}", f"jae {slow}",
            f"cmp rax,[rbp+{K.offset(K.FRONTIER)}]", f"jae {slow}", f"lea rdx,[rax-{K.EMPTY_STRING}]",
            f"bt QWORD PTR [rbp+{K.offset(K.BITMAP)}],rdx", f"jnc {slow}",
            "mov r8,[rbp+rax*8]", f"mov rcx,[rbp+{K.offset(K.FRONTIER)}]", "sub rcx,rax",
            "cmp r8,rcx", f"jae {slow}", "mov rdi,[rbx+r13*8-8]",
            "cmp rdi,r8", f"jae {slow}", "mov [rbp+120],rax", "mov [rbp+24],rdi",
            "mov [rbp+32],r8", "mov QWORD PTR [rbp+112],0",
            "mov rcx,rdx", "shr rdx,6", f"add rdx,{K.BITMAP}", f"mov [rbp+{K.offset(K.BIT_ADDRESS)}],rdx",
            "mov edx,1", "shl rdx,cl", f"mov [rbp+{K.offset(K.BIT_POWER)}],rdx",
            "lea rax,[rax+rdi+1]", "mov [rbx+r13*8-16],rax",
            "mov QWORD PTR [rbx+r13*8-8],0")
    else:
        put("mov rax,[rbp]", f"cmp rax,{K.FRAME_BASE}", f"jb {slow}",
            f"cmp rax,{K.FRAME_LIMIT}", f"jae {slow}")
        if kind == "gc_local":
            put("test r13,r13", f"jz {slow}", "mov rcx,[rbx+r13*8-8]",
                "test rcx,rcx", f"jz {slow}", "lea rdx,[rcx-1]", "test rdx,rcx",
                f"jnz {slow}", f"mov [rbp+{K.offset(K.HOLD)}],rcx", f"or [rbp+rax*8+{K.offset(K.LOCAL_MASK)}],rcx", "dec r13")
        elif kind == "gc_enter":
            put(f"mov QWORD PTR [rbp+rax*8+{K.offset(K.LOCAL_MASK)}],0", f"mov rcx,[rbp+{K.offset(K.ROOTS)}]",
                f"mov [rbp+rax*8+{K.offset(K.SHADOW)}],rcx")
        else:
            assert kind == "gc_reset"
            put(f"mov rcx,[rbp+rax*8+{K.offset(K.SHADOW)}]", f"mov [rbp+{K.offset(K.ROOTS)}],rcx")
    put(f"jmp {done}", slow+":")

def simple_record(e,pc):
    """Recognize exact non-allocating initializers, including temporary roots.
    No instruction before the call is removed; actual arguments are checked
    again in case the allocator is also a jump target.
    """
    from kun_map25 import operand
    c=e.code
    if pc<4 or pc+5>=len(c) or c[pc-4][0]!=16 or c[pc-3]!=(16,3) or c[pc-2][0]!=16 or c[pc-1]!=(16,0):
        return
    n,mask=c[pc-4][1],c[pc-2][1]
    if not 1<=n<=16 or mask>>n or c[pc+1:pc+4]!=[(34,0),(16,0),(26,0)] or c[pc+4][0]!=29:
        return
    def held(i):
        return (i+1<len(c) and c[i]==(34,0) and c[i+1][0]==30 and
                e.gc_hints.get(c[i+1][1])=="gc_hold_heap")
    i=c[pc+4][1]
    if i<=pc+4 or not held(i): return
    i+=2
    fields=[]
    for slot in range(n):
        if c[i:i+2]!=[(34,0),(16,slot)]: return
        i+=2
        val=[]
        depth=0
        # Only side-effect-free scalar expressions. Any exceptional
        # operation replays the original allocation and initializer.
        while i<len(c):
            nxt,source=operand(c,i)
            if source:
                i=nxt
                val.append(source)
                depth+=1
                if depth>3: return
            elif depth>=2 and c[i][0] in (21,22,23,61,62,63,64,65,66):
                if c[i][0] in (65,66) and (val[-1][0]!="literal" or not 0<val[-1][1]<(1<<63)): return
                val.append(("op",c[i][0]))
                i+=1
                depth-=1
            else: break
        if depth!=1 or len(val)>12: return
        if mask&(1<<slot):
            if len(val)!=1: return
            if not held(i): return
            i+=2
        if i>=len(c) or c[i][0]!=30: return
        h=c[i][1]
        if h+16>len(c) or c[h:h+8]!=[(18,5),(18,3),(34,0),(19,0),(18,4),(17,3),(17,4),(27,0)]:
            return
        if c[h+8][0]!=29 or c[h+9:h+16]!=[(17,3),(21,0),(16,1),(21,0),(17,5),(20,0),(31,0)]:
            return
        fields.append(val)
        i+=1
    if held(i):
        return i,mask,fields

def emit_record(e,pc,plan):
    end,mask,fields=plan
    n=len(fields)
    size=((n+4)*8+15)&~15
    fallback=f".Lrecord_normal{pc}"
    put=e.emit
    for i,v in enumerate((n,3,mask,0)):
        put(f"cmp QWORD PTR [rbx+r13*8-{32-8*i}],{v}",f"jne {fallback}")
    put("mov rdx,[rbp]",f"cmp rdx,{K.FIRST_FRAME}",f"jb {fallback}",
        f"cmp rdx,{K.CALL_LIMIT}",f"jae {fallback}","lea r8,[rbp+rdx*8]",
        f"sub rsp,{size}",f"mov [rsp+{size-8}],r11",
        f"mov QWORD PTR [rsp],{n}",f"mov QWORD PTR [rsp+8],{mask}")
    reject=f".Lrecord_replay{pc}"
    regs=("rdi","rsi","rcx")
    ops={21:"add",22:"sub",23:"imul",61:"xor",62:"add",63:"sub",64:"imul"}
    for i,seq in enumerate(fields):
        depth=0
        for kind,val in seq:
            if kind=="op":
                depth-=1
                a,b=regs[depth-1],regs[depth]
                if val in (65,66):
                    put(f"mov rax,{a}","cqo",f"idiv {b}",f"mov {a},"+("rax" if val==65 else "rdx"))
                else:
                    put(f"{ops[val]} {a},{b}")
                    if val in (62,63,64): put(f"jo {reject}")
            else:
                src=str(val) if kind=="literal" else f"[r8+{val*8}]"
                put(f"mov {regs[depth]},{src}")
                depth+=1
        put(f"mov [rsp+{16+8*i}],rdi")
    put("mov rdi,rbp","mov rsi,rsp",f"mov edx,{93 if e.kfc3 else 92}",
        f"movsxd rax,DWORD PTR [r11+{K.COLLECTION_OFFSET}]","add rax,r11",
        "call rax",f"mov r11,[rsp+{size-8}]","mov rcx,[rsp]",f"add rsp,{size}",
        "test eax,eax",f"jz {fallback}","sub r13,3","mov [rbx+r13*8-8],rcx",
        f"jmp .Lp{end}",reject+":",f"add rsp,{size}",fallback+":")
    e.starts.add(end)
    e.stats["record_alloc_sites"]+=1


def tiny_bump(e,pc,done):
    """Only allocate in the already active, published tail nursery.

    The checked slow path owns bootstrap, resize, extension, explicit steps,
    interior holes, object-budget transitions, all GC and diagnostics.
    """
    put=e.emit
    slow=f".Lbump_default{pc}"
    # kfc3.inc asserts the C layout. Frame and guest stack limits were
    # separately checked by the caller before entering this sequence.
    owner=16+(K.HEAP_END-K.EMPTY_STRING)//512
    def slot(index):
        return f"[rbp+{K.offset(index)}]"
    def state(offset):
        return f"[r9+{owner+offset}]"
    put("cmp QWORD PTR [rbx+r13*8-24],1", f"jne {slow}",
        "mov rax,[rbx+r13*8-16]", "or rax,[rbx+r13*8-8]", f"jnz {slow}",
        "mov r8,[rbx+r13*8-32]", "cmp r8,32", f"ja {slow}",
        "test r8,r8", f"jz {slow}",
        f"cmp QWORD PTR [rbp],{K.FIRST_FRAME}", f"jb {slow}",
        f"cmp QWORD PTR [rbp],{K.CALL_LIMIT}", f"jae {slow}",
        f"cmp QWORD PTR {slot(K.ROOTS)},{K.ROOT_LIMIT-32}", f"jae {slow}",
        f"cmp QWORD PTR {slot(K.STEP)},0", f"jne {slow}",
        f"lea r9,[r11+{e.card_delta}]",f"cmp {state(0)},rbp",f"jne {slow}",
        f"mov rax,{slot(K.CYCLES)}",f"cmp {state(8)},rax",f"jne {slow}",
        f"cmp DWORD PTR {state(28)},0",f"jne {slow}",
        f"cmp BYTE PTR {state(36)},0",f"jne {slow}",
        f"mov eax,{state(24)}",f"cmp {slot(K.BLOCKS)},rax",f"jne {slow}",
        f"mov eax,{state(32)}",f"cmp {slot(K.SINCE_GC)},rax",f"jae {slow}",
        f"mov edx,{state(16)}",f"cmp {slot(K.FRONTIER)},rdx",f"jne {slow}",
        f"cmp {state(20)},edx",f"jne {slow}",
        f"cmp QWORD PTR [r9],{K.FIRST_BLOCK}",f"jb {slow}",
        "cmp rdx,[r9]",f"jb {slow}",
        f"lea rsi,[rdx+r8+{K.HEADER_CELLS}]","cmp rsi,[r9+8]",f"ja {slow}",
        f"cmp rsi,{K.HEAP_END}",f"jae {slow}")
    # Current [base,limit) has already been reserved against kfc_limit(m).
    # Initialize the exact header and clear the complete small payload, even
    # when it overlaps reclaimed objects from a previous nursery epoch.
    put(f"lea rax,[r8+{K.HEADER_CELLS}]","mov [rbp+rdx*8],rax",
        "mov QWORD PTR [rbp+rdx*8+8],1","pxor xmm0,xmm0",
        "movdqu [rbp+rdx*8+16],xmm0","mov QWORD PTR [rbp+rdx*8+32],0",
        "mov [rbp+rdx*8+40],r8","lea rdi,[rbp+rdx*8+48]",
        "mov rcx,r8","xor eax,eax","rep stosq",
        "add rdx,5",f"lea rcx,[rdx-{K.EMPTY_STRING}]",
        f"bts QWORD PTR {slot(K.BITMAP)},rcx",
        f"mov {state(16)},esi",f"mov {state(20)},esi",f"inc DWORD PTR {state(24)}",
        f"mov {slot(K.FRONTIER)},rsi",f"cmp {slot(K.HIGH)},rsi","jae 7f",
        f"mov {slot(K.HIGH)},rsi","7:",
        f"inc QWORD PTR {slot(K.BLOCKS)}",f"inc QWORD PTR {slot(K.SINCE_GC)}",
        f"lea rax,[r8+{K.HEADER_CELLS}]",f"add rax,{slot(K.CELLS)}",
        f"mov {slot(K.CELLS)},rax",f"cmp {slot(K.PEAK)},rax","jae 7f",
        f"mov {slot(K.PEAK)},rax","7:",
        "sub r13,3","mov [rbx+r13*8-8],rdx")
    if os.getenv("KUN_BUMP_TRACE")=="1":
        put("push r11","mov eax,1","mov edi,2","lea rsi,[rip+7f]","mov edx,9",
            "syscall","pop r11","jmp 8f",'7: .ascii "KFC bump"','  .byte 10',"8:")
    put(f"jmp {done}",slow+":")
    e.stats["tiny_bump_sites"]+=1
