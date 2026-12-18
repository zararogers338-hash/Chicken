"""Checked lowering of private record producers and projection expressions.

The compiler matches the original, validated Feed. Constructor plans describe
real objects in creation order. A plan is atomic only across a sequence that
contains neither a possible collection nor an externally visible operation.
"""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
import os

import kfc_abi as K
import kun_opt as opt

MARKER = b"KUN2915_RECORDS_V1"
EDGE = 1 << 32
PARAMETER = 2 << 32
HOLD = ("DUP", "CALL gc_hold_heap")
ARITH = {"ADD":"add", "SUB":"sub", "MUL":"imul", "IADD":"add", "ISUB":"sub",
         "IMUL":"imul", "XOR":"xor"}
FIELDS = "352274d7e69ff57169e35a79e465184e595f32b62e031710fa577206882e326d"


class Reject(Exception):
    pass


def need(predicate):
    if not predicate:
        raise Reject


@dataclass
class Body:
    count: int
    refs: set
    code: list


def bodies(raw):
    """A single ordinary return. The only allowed side exits are allocation faults."""
    blocks = opt.parse(raw)
    graph = opt.Graph(blocks)
    a, b = graph.index.get("arr_get"), graph.index.get("arr_fault")
    if a is None or b is None:
        return {}
    helpers = "\n".join(opt.emit(blocks[a:b]))+"\n"
    if hashlib.sha256(helpers.encode()).hexdigest() != FIELDS:
        return {}
    result = {}
    for h, head in enumerate(blocks[:-2]):
        if (len(head.labels)!=1 or not head.labels[0].startswith('f')
                or not head.labels[0][1:].isdigit() or head.last_op()!="JZ"
                or not 0<head.code[0].pos.row<1000000
                or tuple(x.asm() for x in head.code[:-1])!=opt._GUARD):
            continue
        error, entry = blocks[h+1:h+3]
        if (error.labels or error.last_op()!="JMP" or error.code[-1].arg!="hcl_msg311"
                or entry.labels!=[head.code[-1].arg]
                or tuple(x.asm() for x in entry.code[:len(opt._ENTER_FRAME)])!=opt._ENTER_FRAME):
            continue
        code=entry.code[len(opt._ENTER_FRAME):]
        count=opt.slot_write(code,0)
        if count>16:
            continue
        refs=set()
        j=0
        for s in range(count,0,-1):
            if opt.slot_write(code,j)!=s:
                break
            j+=6
            if tuple(x.asm() for x in code[j:j+2])==(f"LIT {1<<(s-1)}","CALL gc_local"):
                refs.add(s-1)
                j+=2
        else:
            seq=code[j:]
            i=h+2
            while seq and len(seq)<=512 and i+2<len(blocks) and seq[-1].op=="JZ":
                fault, cont=blocks[i+1:i+3]
                if (len(seq)<9 or seq[-5].asm()!="CALL gc_alloc" or
                        tuple(x.asm() for x in seq[-4:-1])!=("DUP","LIT 0","EQ") or
                        fault.labels or fault.last_op()!="JMP" or
                        fault.code[0].asm()!="CALL hcl_e305" or fault.code[-1].arg!="hcl_msg305"
                        or cont.labels!=[seq[-1].arg]):
                    break
                seq=seq[:-4]+cont.code
                i+=2
            if len(seq)<=512 and tuple(x.asm() for x in seq[-len(opt._LEAVE):])==opt._LEAVE:
                result[head.labels[0]]=Body(count,refs,seq[:-len(opt._LEAVE)])
    return result


class Factory:
    """Expand only a bounded finite set of constructor calls, including nested new."""
    def __init__(self, units, limit=255):
        self.limit=limit
        self.units=units
        self.nodes=[]
        self.nesting=0
        self.calculations=[]

    def compile(self, name, args, level):
        need(level<=24)
        self.nesting=max(self.nesting,level)
        fn=self.units[name]
        need(len(args)==fn.count)
        code=fn.code
        i=0

        def take(*ops):
            nonlocal i
            if tuple(x.asm() for x in code[i:i+len(ops)])!=ops:
                return False
            i+=len(ops)
            return True

        def record(depth):
            nonlocal i
            need(depth<=24 and len(self.nodes)<self.limit)
            n,mask=code[i].arg,code[i+2].arg
            need(code[i].op=="LIT" and code[i+2].op=="LIT" and 1<=n<=16 and mask>>n==0)
            need(take(f"LIT {n}","LIT 3",f"LIT {mask}","LIT 0","CALL gc_alloc",*HOLD))
            index=len(self.nodes)
            fields=[n+(mask<<8)]
            self.nodes.append(fields)
            for slot in range(n):
                need(take("DUP",f"LIT {slot}"))
                values=[]
                while i<len(code) and code[i].asm()!="CALL arr_set":
                    x=code[i]
                    if x.op=="LIT" and i+4<len(code) and code[i+4].asm()=="CALL gc_alloc":
                        values.append(record(depth+1))
                    elif x.op=="LIT":
                        values.append(x.arg)
                        i+=1
                    elif x.op=="LOAD":
                        local=opt.slot_read(code,i)
                        need(1<=local<=len(args))
                        values.append(args[local-1])
                        i+=4
                        if local-1 in fn.refs:
                            need(take(*HOLD))
                    elif x.op in ARITH and len(values)>=2:
                        right=values.pop()
                        left=values.pop()
                        need(left>>32!=1 and right>>32!=1)
                        at=self.arity+len(self.calculations)
                        need(at<16)
                        self.calculations.append((x.op,left,right))
                        values.append(PARAMETER+at)
                        i+=1
                    elif x.op=="CALL" and x.arg in self.units:
                        arity=self.units[x.arg].count
                        need(len(values)>=arity)
                        part=values[len(values)-arity:]
                        del values[len(values)-arity:]
                        values.append(self.compile(x.arg,part,level+1))
                        i+=1
                        need(take(*HOLD))
                    else:
                        raise Reject
                need(len(values)==1 and take("CALL arr_set"))
                word=values[0]
                need((word>>32!=1 or mask&(1<<slot)) and
                     (word>>32!=0 or not mask&(1<<slot)))
                fields.append(word)
            need(take(*HOLD))
            return EDGE+index

        result=record(0)
        if i<len(code):
            # Compiler-generated let t = new ...; return t
            local=opt.slot_write(code,i)
            need(local==fn.count+1)
            i+=6
            need(take(f"LIT {1<<(local-1)}","CALL gc_local","CALL gc_reset"))
            need(opt.slot_read(code,i)==local)
            i+=4
            need(take(*HOLD))
        need(i==len(code))
        return result

    def plan(self,name):
        arity=self.arity=self.units[name].count
        self.compile(name,[PARAMETER+i for i in range(arity)],1)
        words=[x for row in self.nodes for x in row]
        need(len(words)<=960)
        size=arity+len(self.calculations)
        return (arity,self.nesting,[0x52454331,len(self.nodes),len(words),size]+words,self.calculations)


def projection(name,units,ready,level=0):
    """Build a DAG of checked field loads and scalar arithmetic. Cycles bail out."""
    if name in ready:
        return ready[name]
    need(level<24)
    body=units[name]
    need(body.count==1 and body.refs=={0})
    code=body.code
    stack=[]
    depth,weight,has_field=1,0,False
    i=0
    while i<len(code):
        x=code[i]
        if opt.slot_read(code,i)==1:
            stack.append(("param",))
            i+=4
        elif x.op=="LIT":
            stack.append(("literal",x.arg))
            i+=1
        elif tuple(z.asm() for z in code[i:i+2])==HOLD and stack:
            i+=2
        elif x.asm()=="CALL arr_get" and len(stack)>=2:
            key=stack.pop()
            need(key[0]=="literal" and key[1]<63)
            stack.append(("field",stack.pop(),key[1]))
            has_field=True
            i+=1
        elif x.op=="CALL" and x.arg in units and stack:
            child=projection(x.arg,units,ready,level+1)
            depth=max(depth,child[1]+1)
            weight+=child[2]
            stack.append(("call",x.arg,stack.pop()))
            i+=1
        elif x.op in ARITH and len(stack)>=2:
            right=stack.pop()
            stack.append((x.op,stack.pop(),right))
            i+=1
        else:
            raise Reject
    need(len(stack)==1 and has_field and depth<=24 and weight<65536)
    ready[name]=(stack[0],depth,weight+1)
    return ready[name]


def scope_image(nodes):
    """Private records retain lengths and all fields. Edges become offsets.
    The six-cell tracing header is not required in a noncollecting region.
    """
    starts=[]
    size=0
    for row in nodes:
        starts.append(size)
        size+=len(row)
    need(size<=32768)
    image=[]
    for i,row in enumerate(nodes):
        image.append(len(row)-1)
        for slot,value in enumerate(row[1:]):
            if row[0]&(256<<slot):
                need(EDGE<=value<PARAMETER and i<value-EDGE<len(nodes))
                value=starts[value-EDGE]
            else:
                need(value<EDGE)
            image.append(value)
    return image


def scalar_result(nodes,readers,reader):
    """Prove every projection is in bounds and that no record can escape.

    Track only reference kinds and identity. No field value, arithmetic or
    final scalar is evaluated by this proof. The emitted reader performs
    every projection and checked operation using the freshly built records.
    """
    quota=131072
    def prove(expr,receiver):
        nonlocal quota
        quota-=1
        need(quota>=0)
        op=expr[0]
        if op=="param":
            return receiver
        if op=="literal":
            return None
        if op=="field":
            index=prove(expr[1],receiver)
            need(index is not None and 0<=index<len(nodes))
            row=nodes[index]
            slot=expr[2]
            need(0<=slot<len(row)-1)
            if row[0]&(256<<slot):
                return row[slot+1]-EDGE
            return None
        if op=="call":
            arg=prove(expr[2],receiver)
            need(arg is not None)
            return prove(readers[expr[1]][0],arg)
        need(op in ARITH)
        need(prove(expr[1],receiver) is None and prove(expr[2],receiver) is None)
        return None
    need(prove(readers[reader][0],0) is None)


def scopes(e,units,positions,readers,plans):
    if not e.scope_enabled:
        return {}
    code=e.code
    reverse={pc:name for name,pc in positions.items()}
    budget=65536
    found={}
    images={}
    checked=set()
    skipped=set()
    for pc,(opcode,target) in enumerate(code):
        if opcode!=30 or target not in reverse or pc+4>=len(code):
            continue
        # The object is consumed exactly once, with no intervening effect.
        if (code[pc+1]!=(34,0) or code[pc+2][0]!=30 or
                e.gc_hints.get(code[pc+2][1])!="gc_hold_heap" or code[pc+3][0]!=30):
            continue
        consumer=code[pc+3][1]
        reader=reverse.get(consumer)
        name=reverse[target]
        if (reader not in readers or units[name].count or len(found)>=64
                or len(skipped)>=64 or (target,consumer) in skipped):
            continue
        try:
            if target not in images:
                factory=Factory(units,8192)
                factory.arity=0
                factory.compile(name,[],1)
                need(not factory.calculations)
                nodes=factory.nodes
                image=scope_image(nodes)
                need(len(image)<=budget)
                budget-=len(image)
                images[target]=(nodes,image,factory.nesting)
            nodes,image,depth=images[target]
            if (target,consumer) not in checked:
                scalar_result(nodes,readers,reader)
                checked.add((target,consumer))
            found[pc]=(reader,image,len(nodes),max(depth,readers[reader][1]))
            # Larger constructors can be eligible only in this exact scope.
            # All other callers retain the normal procedure.
            plans.setdefault(target,('scope',None,None,None))
        except (Reject,RecursionError,IndexError,KeyError):
            skipped.add((target,consumer))
    return found


def emit_scope(e,pc,target):
    reader,image,count,depth=e.scoped_records[pc]
    label=f".Limage18_{target}"
    slow=f".Lscope_slow{pc}"
    put=e.emit
    put("cmp r13,49152",f"ja {slow}","cmp DWORD PTR [r14],49152",f"ja {slow}",
        f"cmp QWORD PTR [rbp],{K.FRAME_LIMIT-(depth+2)*K.FRAME_CELLS}",f"jae {slow}",
        f"cmp QWORD PTR [rbp+{K.offset(K.ROOTS)}],{K.ROOT_LIMIT-16384}",f"ja {slow}",
        "sub rsp,32","mov [rsp+24],r11",f"mov QWORD PTR [rsp],{pc+1}",
        f"mov QWORD PTR [rsp+8],{count}",f"mov QWORD PTR [rsp+16],{len(image)}",
        "mov rdi,rbp","mov rsi,rsp","mov edx,184",
        f"movsxd rax,DWORD PTR [r11+{K.COLLECTION_OFFSET}]","add rax,r11",
        "call rax","mov r11,[rsp+24]","add rsp,32","test eax,eax",f"jz {slow}",
        "mov eax,eax","lea r8,[rbp+rax*8]","mov rdi,r8",f"lea rsi,[rip+{label}]",
        f"mov ecx,{len(image)}","rep movsq","xor edi,edi",
        "mov r10,rsp",f"lea r9,[rip+.Lscope_abort{pc}]",
        f"call .Lscope_read_{reader}","mov [rbx+r13*8],rax","inc r13")
    trace(e,pc,f"scope {count}")
    put(f"jmp .Lp{pc+4}")
    if label not in e.record_labels:
        e.record_labels.add(label)
        put(".balign 32",label+":")
        for j in range(0,len(image),8):
            put(".quad "+','.join(str(x) for x in image[j:j+8]))
    emit_reader(e,reader,scoped=True)
    put(f".Lscope_abort{pc}:","mov rsp,r10",slow+":")
    e.stats["scoped_record_sites"]+=1


def prepare(e, raw, runtime):
    e.static_records16=b"KUN2916_TABLE_V1" in runtime and os.getenv("KUN_STATIC_RECORDS")!="off"
    e.gc_wide16=b"KUN2916_GC_V1" in runtime and os.getenv("KUN_GC16")!="off"
    e.hot_records17=b"KUN2917_GRAPH_V1" in runtime and os.getenv("KUN_HOT_RECORDS")!="off"
    import b29_chain
    e.record_plans.update(b29_chain.prepare(e,raw,runtime))
    if (not e.alloc_fast or MARKER not in runtime or os.getenv("KUN_RECORD_PLAN")=="off"
            or "CALL arr_set\n" not in raw or "CALL gc_alloc\n" not in raw):
        return
    units=bodies(raw)
    if not units:
        return
    positions={}
    pc=0
    for block in e.graph.blocks:
        for tag in block.labels:
            if tag in units:
                positions[tag]=pc
        pc+=len(block.code)
    if pc+1!=len(e.code):
        return
    plans={}
    projected={}
    budget=32768
    for name,pc in positions.items():
        try:
            arity,depth,data,calculations=Factory(units).plan(name)
            if len(data)<=budget:
                budget-=len(data)
                plans[pc]=("build",arity,depth,(data,calculations))
            continue
        except (Reject,IndexError,RecursionError):
            pass
        try:
            _,depth,_=projection(name,units,projected)
            plans[pc]=("read",1,depth,name)
        except (Reject,IndexError,RecursionError):
            pass
    e.scope_enabled=(b"KUN2918_SCOPE_V1" in runtime and e.static_records16 and
                     e.hot_records17 and os.getenv("KUN_SCOPED_RECORDS")!="off" and
                     os.getenv("KUN_KFC3_TRACE")!="1" and os.getenv("KUN_RECORD_TRACE")!="1")
    e.scoped_records=scopes(e,units,positions,projected,plans)
    e.record_plans.update(plans)
    e.record_reads=projected
    e.record_labels=set()


def emit(e,pc,target):
    kind,argc,depth,data=e.record_plans[target]
    if e.kfc3 and pc in getattr(e,"scoped_records",{}):
        emit_scope(e,pc,target)
    if kind=="scope":
        return
    if kind=="chain":
        import b29_chain
        return b29_chain.emit(e,pc,target)
    put=e.emit
    slow=f".Lrecord_call{pc}"
    done=f".Lp{pc+1}"
    # The matched bodies have at most 512 explicit instructions and depth
    # at most 24. A 16K margin bounds all nested guest stack/root effects.
    put(f"cmp r13,{argc}",f"jb {slow}","cmp r13,49152",f"ja {slow}",
        "cmp DWORD PTR [r14],49152",f"ja {slow}",
        f"cmp QWORD PTR [rbp],{K.FRAME_LIMIT-(depth+2)*K.FRAME_CELLS}",f"jae {slow}",
        f"cmp QWORD PTR [rbp+{K.offset(K.ROOTS)}],{K.ROOT_LIMIT-16384}",f"ja {slow}")
    if kind=="build":
        data,calculations=data
        size=((len(data)+data[3]+1)*8+15)&~15
        table=f".Lrecord_words{target}"
        if e.static_records16 and not data[3]:
            adaptive=e.kfc3 and e.hot_records17
            if adaptive:
                e.stats["hot_record_sites"]+=1
            # No dynamic words or references to native scratch space. Pass
            # the read-only table directly. Zero means replay, eax is the
            # real positive KFC root otherwise.
            put("sub rsp,16","mov [rsp],r11",f"lea rsi,[rip+{table}]",
                "mov rdi,rbp",f"mov edx,{182 if adaptive else 163 if e.kfc3 else 162}",
                f"movsxd rax,DWORD PTR [r11+{K.COLLECTION_OFFSET}]","add rax,r11",
                "call rax","mov r11,[rsp]","add rsp,16","test eax,eax",f"jz {slow}",
                "mov ecx,eax","and eax,1073741823","mov [rbx+r13*8],rax","inc r13")
            if adaptive and os.getenv("KUN_HOT_TRACE")=="1":
                put("test ecx,1073741824",f"jz .Lcold_record{pc}")
                trace(e,pc,"hot")
                put(f".Lcold_record{pc}:")
            trace(e,pc,"static")
        else:
            put(f"sub rsp,{size}", f"mov [rsp+{size-8}],r11",
                f"lea rsi,[rip+{table}]", "mov rdi,rsp", f"mov ecx,{len(data)}","rep movsq")
            for i in range(argc):
                put(f"mov rax,[rbx+r13*8-{8*(argc-i)}]",f"mov [rdi+{i*8}],rax")
            # Evaluate only pure operations. An overflow takes the original
            # call, including every earlier allocation and original trap site.
            def source(v):
                return f"[rdi+{8*(v-PARAMETER)}]" if v>=PARAMETER else str(v)
            for k,(op,left,right) in enumerate(calculations):
                put(f"mov rax,{source(left)}",f"mov rcx,{source(right)}",
                    f"{ARITH[op]} rax,rcx")
                if op.startswith("I"):
                    put(f"jo .Lbad_record{pc}")
                put(f"mov [rdi+{8*(argc+k)}],rax")
            put("mov rdi,rbp","mov rsi,rsp",f"mov edx,{161 if e.kfc3 else 160}",
                f"movsxd rax,DWORD PTR [r11+{K.COLLECTION_OFFSET}]","add rax,r11",
                "call rax",f"mov r11,[rsp+{size-8}]","mov rcx,[rsp]",f"add rsp,{size}",
                "test eax,eax",f"jz {slow}",f"add r13,{1-argc}","mov [rbx+r13*8-8],rcx")
        trace(e,pc,f"build {data[1]}")
        put(f"jmp {done}")
        if calculations:
            put(f".Lbad_record{pc}:",f"add rsp,{size}",f"jmp {slow}")
        if table not in e.record_labels:
            e.record_labels.add(table)
            put(".p2align 3",table+":")
            for j in range(0,len(data),8):
                put(".quad "+",".join(str(v) for v in data[j:j+8]))
        e.stats["record_factory_sites"]+=1
        e.stats["record_batch_max"]=max(e.stats["record_batch_max"],data[1])
    else:
        # A failed projection has no side effects. Unwind the private native
        # scratch stack and replay the original checked guest call in full.
        put("mov rdi,[rbx+r13*8-8]","mov r10,rsp",f"lea r9,[rip+.Lrecord_abort{pc}]",
            f"call .Lproject_{data}","mov [rbx+r13*8-8],rax")
        trace(e,pc,f"read {depth}")
        put(f"jmp {done}")
        emit_reader(e,data)
        put(f".Lrecord_abort{pc}:","mov rsp,r10")
        e.stats["record_read_sites"]+=1
    put(slow+":")


def trace(e,pc,event):
    """Opt-in instrumentation; log after success, never on a speculative entry."""
    heated=event.split()[0] in ("hot","chain","undo","suffix","scope")
    if os.getenv("KUN_HOT_TRACE" if heated else "KUN_RECORD_TRACE")=="1":
        label=f".Ltrace_record{pc}_{event.split()[0]}"
        message=("B29 hot " if heated else "B29 record ")+event
        e.emit("push r11","mov eax,1","mov edi,2",f"lea rsi,[rip+{label}]",
               f"mov edx,{len(message)+1}","syscall","pop r11","jmp 8f",
               label+":",f'.ascii "{message}"',".byte 10","8:")


def emit_reader(e,name,scoped=False):
    prefix=".Lscope_read_" if scoped else ".Lproject_"
    label=prefix+name
    if label in e.record_labels:
        return
    e.record_labels.add(label)
    put=e.emit
    children=[]
    def expression(node):
        op=node[0]
        if op=="param":
            put("mov rax,rdi")
        elif op=="literal":
            put(f"mov eax,{node[1]}")
        elif op=="field":
            expression(node[1])
            idx=node[2]
            if scoped:
                put(f"mov rax,[r8+rax*8+{(idx+1)*8}]")
            else:
                put(f"cmp rax,{K.FIRST_BLOCK}","jb 9f",f"cmp rax,{K.HEAP_END-idx-1}",
                    "jae 9f",f"cmp QWORD PTR [rbp+rax*8],{idx}","jbe 9f",
                    f"mov rax,[rbp+rax*8+{(idx+1)*8}]")
        elif op=="call":
            expression(node[2])
            children.append(node[1])
            put("push rdi","mov rdi,rax",f"call {prefix}{node[1]}","pop rdi")
        else:
            expression(node[1])
            put("push rax")
            expression(node[2])
            put("mov rcx,rax","pop rax",f"{ARITH[op]} rax,rcx")
            if op.startswith("I"):
                put("jo 9f")
    put(label+":")
    expression(e.record_reads[name][0])
    put("ret","9:","jmp r9")
    for child in children:
        emit_reader(e,child,scoped)
