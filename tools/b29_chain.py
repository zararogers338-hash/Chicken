"""Checked scalar/array procedures, including recursive call components.

Analyze unoptimized Feed before frame elision. A complete call graph is
lowered only for a sealed set of pure integer and scalar-array operations.
The regular checked CHN3 call is retained at every entry.
"""
from dataclasses import dataclass, field
import hashlib
import os
import sys

import kfc_abi as K
import kun_opt as opt
from kun_gc271 import INDEX_ABI

CAPABILITY=b"KUN2917_GRAPH_V1"
PRELUDE="""
typedef __UINT64_TYPE__ U;
typedef __INT64_TYPE__ I;
typedef struct {U value,error;} Result;
#define REPLAY ((Result){0,1})
#define OK(x) ((Result){(x),0})
"""
OPS={"ADD":"+","SUB":"-","MUL":"*","LT":"<","EQ":"==","XOR":"^","ILT":"<"}
SIGNED={"IADD":"add","ISUB":"sub","IMUL":"mul"}
DIV={"DIV":"/","MOD":"%","IDIV":"/","IMOD":"%"}
HOLD=("DUP","CALL gc_hold_heap")


class Reject(Exception):
    pass


def require(ok):
    if not ok:
        raise Reject


@dataclass
class Function:
    key: int
    block: int
    start: int
    argc: int
    refs: frozenset
    suffix: str=""
    reads: bool=False
    loop: bool=False
    calls: list=field(default_factory=list)
    writes: set=field(default_factory=set)
    source: str=""
    journal: bool=False
    fresh: frozenset=frozenset()
    lean: bool=False

    def prototype(self):
        return f"static Result f{self.key}(U*m,OPTIONAL_LOG unsigned level"+''.join(
            f",U v{i}" for i in range(1,self.argc+1))+")"

    def mask(self,slots):
        return sum(1<<(i-1) for i in slots)


def discover(blocks):
    table={}
    for h,b in enumerate(blocks[:-2]):
        if (len(b.labels)!=1 or not b.labels[0].startswith("f")
                or not b.labels[0][1:].isdecimal() or b.last_op()!="JZ"
                or not 0<b.code[0].pos.row<1000000
                or tuple(x.asm() for x in b.code[:-1])!=opt._GUARD):
            continue
        err,body=blocks[h+1:h+3]
        if (err.labels or err.last_op()!="JMP" or err.code[-1].arg!="hcl_msg311"
                or body.labels!=[b.code[-1].arg]
                or tuple(x.asm() for x in body.code[:len(opt._ENTER_FRAME)])!=opt._ENTER_FRAME):
            continue
        j=len(opt._ENTER_FRAME)
        argc=opt.slot_write(body.code,j)
        if not 1<=argc<=12:
            continue
        refs=set()
        for i in range(argc,0,-1):
            if opt.slot_write(body.code,j)!=i:
                break
            j+=6
            if tuple(x.asm() for x in body.code[j:j+2])==(f"LIT {1<<(i-1)}","CALL gc_local"):
                refs.add(i)
                j+=2
        else:
            # A straight-line prefix of local scalar arrays still executes
            # in the original runtime. The native entry can start at the
            # final checked gc_reset, after allocation and rooting.
            i=h+2
            anchor=""
            arguments=argc
            while argc<12 and i+2<len(blocks):
                code=blocks[i].code[j:]
                if (len(code)!=9 or code[0].op!="LIT" or
                        tuple(x.asm() for x in code[1:-1])!=
                        ("LIT 1","LIT 0","LIT 0","CALL gc_alloc","DUP","LIT 0","EQ") or
                        code[-1].op!="JZ" or blocks[i+2].labels!=[code[-1].arg]):
                    break
                after=blocks[i+2].code
                if (tuple(x.asm() for x in after[:2])!=HOLD
                        or opt.slot_write(after,2)!=argc+1
                        or tuple(x.asm() for x in after[8:11])!=
                        (f"LIT {1<<argc}","CALL gc_local","CALL gc_reset")):
                    break
                argc+=1
                refs.add(argc)
                i+=2
                j=11
                anchor=blocks[i].labels[0]
            table[b.labels[0]]=Function(h,i,j,argc,frozenset(refs),anchor,
                                         fresh=frozenset(range(arguments+1,argc+1)))
    return table


def translate(fn,graph,table):
    """Propagate stack kinds to a fixed point, including branch joins.

    Positive kinds denote array aliases of an incoming argument, zero a
    scalar, negative a checked address that cannot escape the current block.
    """
    blocks=graph.blocks
    todo=[(fn.block,())]
    entered={}
    code=[]
    max_sp=holds=ret_count=0
    locals_used=set()
    while todo:
        i,signature=todo.pop()
        if i in entered:
            require(entered[i]==signature)
            continue
        require(fn.block<=i<len(blocks) and len(entered)<(256 if fn.suffix else 96))
        entered[i]=signature
        block=blocks[i]
        require(not block.guard and not block.metadata and
                all(s.startswith('b') and s[1:].isdigit() for s in block.labels))
        src=block.code[fn.start:] if i==fn.block else block.code
        st=list(signature)
        code.append(f"L{i}:;")
        j=0
        ended=False
        while j<len(src):
            op=src[j]
            at=opt.slot_read(src,j)
            dest=opt.slot_write(src,j)
            top=len(st)
            require(top<=28 and len(code)<(1600 if fn.suffix else 480))
            max_sp=max(max_sp,top+1)
            if at:
                st.append(at if at in fn.refs else 0)
                code.append(f"s{top}=v{at};")
                locals_used.add(at)
                j+=4
                continue
            if dest:
                require(dest not in fn.refs and st.pop()==0)
                locals_used.add(dest)
                code.append(f"v{dest}=s{top-1};")
                j+=6
                continue
            if tuple(x.asm() for x in src[j:j+len(opt._LEAVE)])==opt._LEAVE:
                require(st==[0] and j+len(opt._LEAVE)==len(src))
                code.append("return OK(s0);")
                ended=True
                ret_count+=1
                break
            if op.op=="LIT":
                st.append(0)
                code.append(f"s{top}={op.arg}ULL;")
            elif op.asm()=="CALL gc_reset":
                pass
            elif tuple(x.asm() for x in src[j:j+2])==HOLD:
                require(st[-1]>0)
                holds+=1
                j+=2
                continue
            elif op.op=="GET":
                kind=st[-1]
                require(kind!=0)
                code.append(f"s{top-1}=m[s{top-1}];")
                fn.reads=True
                st[-1]=0
            elif op.op=='DUP':
                require(st[-1]==0)
                st.append(0)
                code.append(f"s{top}=s{top-1};")
            elif op.op=='DROP':
                require(st.pop()==0)
            elif op.op in OPS or op.op in SIGNED or op.op in DIV:
                require(st.pop()==0 and st[-1]==0)
                a,b=f"s{top-2}",f"s{top-1}"
                if op.op in SIGNED:
                    code.append(f"if(__builtin_{SIGNED[op.op]}_overflow((I){a},(I){b},&tmp))return REPLAY; {a}=(U)tmp;")
                elif op.op in DIV:
                    code.append(f"if(!{b})return REPLAY;")
                    if op.op.startswith('I'):
                        code.append(f"if({a}==(1ULL<<63)&&{b}==~0ULL)return REPLAY;")
                        code.append(f"{a}=(U)((I){a}{DIV[op.op]}(I){b});")
                    else:
                        code.append(f"{a}={a}{DIV[op.op]}{b};")
                elif op.op=="ILT":
                    code.append(f"{a}=((I){a}<(I){b});")
                else:
                    code.append(f"{a}={a}{OPS[op.op]}{b};")
            elif op.asm()=="STORE 5":
                require(st.pop()==0 and src[j+1].asm()=="CALL hcl_index")
                code.append(f"pending=s{top-1};")
            elif op.asm()=="CALL hcl_index":
                require(j+2==len(src) and src[j+1].op=='JZ')
                fail=blocks[i+1]
                require(fail.last_op()=='JMP' and fail.code[-1].arg=='hcl_msg302'
                        and fail.code[0].asm()=='CALL hcl_e302'
                        and graph.index[src[j+1].arg]==i+2)
                require(st.pop()==0 and st[-1]>0)
                # No allocation, collection or handle replacement is admitted.
                code.append(f"if(s{top-1}>=m[s{top-2}])return REPLAY;")
                code.append(f"s{top-2}+=1+s{top-1};")
                st[-1]=-st[-1]
                successor=blocks[i+2].code
                if j and src[j-1].asm()=="STORE 5":
                    require(tuple(x.asm() for x in successor[:2])==('LOAD 5','PUT'))
                else:
                    require(successor[0].op=='GET')
                code.append(f"goto L{i+2};")
                todo.append((i+2,tuple(st)))
                ended=True
                break
            elif op.asm()=="LOAD 5":
                require(st[-1]<0 and src[j+1].op=="PUT")
                fn.writes.add(-st.pop())
                code.append(f"PUT_CHECKED(s{top-1},pending);")
                j+=2
                continue
            elif op.op=='CALL' and op.arg in table:
                other=table[op.arg]
                require(not other.suffix)
                n=other.argc
                require(n<=top)
                args=tuple(st[-n:])
                require(all((k>0 if a in other.refs else k==0)
                            for a,k in enumerate(args,1)))
                fn.calls.append((op.arg,args))
                text=','.join(f's{k}' for k in range(top-n,top))
                code.append(f"out=f{other.key}(m,FORWARD_LOG level+1,{text});if(out.error)return REPLAY;")
                code.append(f"s{top-n}=out.value;")
                del st[-n:]
                st.append(0)
            elif fn.suffix and op.op in ('PRINT','IPRINT','FPRINT','WRITE'):
                code.append("return REPLAY;")
                ended=True
                break
            elif op.op in ('JZ','JMP'):
                require(j+1==len(src))
                jump=graph.index[op.arg]
                require(jump>fn.block)
                if jump<=i:
                    require(j and src[j-1].asm()=="CALL gc_reset")
                    fn.loop=True
                if op.op=='JZ':
                    require(st.pop()==0)
                    if (jump==i+2 and blocks[i+1].last_op()=="JMP" and
                            blocks[i+1].code[-1].arg in ("hcl_msg303","hcl_msg304")):
                        code.append(f"if(s{top-1})return REPLAY; goto L{jump};")
                        todo.append((jump,tuple(st)))
                        ended=True
                        break
                    code.append(f"if(!s{top-1})goto L{jump};")
                else:
                    code.append(f"goto L{jump};")
                    ended=True
                todo.append((jump,tuple(st)))
            else:
                raise Reject
            j+=1
        if not ended:
            todo.append((i+1,tuple(st)))
            code.append(f"goto L{i+1};")
    require(ret_count and holds<=(160 if fn.suffix else 48))
    declarations=[f'U s{i}=0;' for i in range(max_sp)]
    declarations.extend(f'U v{i}=0;' for i in sorted(locals_used) if i>fn.argc)
    # A bounded native stack leaves the original path to diagnose deeper
    # recursion, including the precise E0311 position.
    fn.source=fn.prototype()+"{\nif(level>=192)return REPLAY; I tmp; U pending=0; Result out;\n"+\
        ''.join(declarations)+'\n'+'\n'.join(code)+"\nreturn REPLAY;\n}"


def closure(graph,table):
    valid={}
    for name,fn in table.items():
        try:
            translate(fn,graph,table)
            valid[name]=fn
        except (Reject,IndexError,KeyError):
            if os.getenv("KUN_CHAIN_EXPLAIN")=="1":
                import traceback
                print("chain reject",name,fn.block,fn.suffix,file=sys.stderr)
                traceback.print_exc(limit=3)
            continue
    # Never accept a caller whose callee was rejected or became invalid.
    changed=True
    while changed:
        changed=False
        for name,fn in list(valid.items()):
            if any(target not in valid for target,_ in fn.calls):
                del valid[name]
                changed=True
    changed=True
    while changed:
        changed=False
        for fn in valid.values():
            size=len(fn.writes)
            for target,args in fn.calls:
                for slot in tuple(valid[target].writes):
                    fn.writes.add(args[slot-1])
            changed|=size!=len(fn.writes)
    return valid


JOURNAL="""
typedef struct { U n,addr[256],old[256]; } Journal;
static inline int save(Journal *log,U *m,U a) {
    if(!log)return 1;
    if(log->n==256)return 0;
    log->addr[log->n]=a;
    log->old[log->n++]=m[a];
    return 1;
}
static inline void restore_log(Journal *log,U *m) {
    while(log->n){ U i=--log->n; m[log->addr[i]]=log->old[i]; }
}
"""


def sparse_entry(fn,valid):
    # Long recursive traversals and regions with local arrays use a shared
    # backing-store checkpoint. A short helper touching a few elements of
    # an arbitrary external array must not copy all of it on every call.
    if not fn.writes or fn.suffix:
        return False
    done=set()
    def acyclic(item,active):
        if item.key in active:
            return False
        if item.key in done:
            return True
        if not all(acyclic(valid[callee],active|{item.key}) for callee,_ in item.calls):
            return False
        done.add(item.key)
        return True
    return acyclic(fn,set())


def prepare(e,raw,runtime):
    if (not e.alloc_fast or CAPABILITY not in runtime or os.getenv("KUN_HOT_ARRAYS")=="off" or
            os.getenv("KUN_B29_NUMERIC")=="off"):
        return {}
    i=raw.find("LABEL hcl_index\n")
    j=raw.find("LABEL hcl_errnum\n",i)
    if i<0 or j<i or hashlib.sha256(raw[i:j].encode()).hexdigest()!=INDEX_ABI:
        return {}
    blocks=opt.parse(raw)
    table=discover(blocks)
    if len(table)>256:
        return {}
    valid=closure(opt.Graph(blocks),table)
    sites={}
    anchors={fn.suffix:n for n,fn in valid.items() if fn.suffix and fn.loop and fn.calls}
    pc=0
    for b in e.graph.blocks:
        for tag in b.labels:
            fn=valid.get(tag)
            if fn and not fn.suffix:
                recursive=any(callee==tag for callee,_ in fn.calls)
                if recursive or (fn.refs and (fn.calls or fn.loop)):
                    sites[pc]=tag
            if tag in anchors:
                name=anchors[tag]
                src=blocks[valid[name].block].code[:11]
                if b.code[:11]==src and pc+10<len(e.code):
                    sites[pc+10]=name
        pc+=len(b.code)
    if not sites or pc+1!=len(e.code):
        return {}
    reachable=set(sites.values())
    pending=list(reachable)
    while pending:
        name=pending.pop()
        for other,_ in valid[name].calls:
            if other not in reachable:
                reachable.add(other)
                pending.append(other)
    if len(reachable)>48:
        return {}
    lean=b"KUN2918_SCOPE_V1" in runtime and os.getenv("KUN_LEAN_CHAINS")!="off"
    for name in sites.values():
        fn=valid[name]
        fn.journal=sparse_entry(fn,valid)
        fn.lean=lean and (fn.journal or fn.writes<=fn.fresh)
    journal=any(valid[name].journal for name in sites.values())
    bodies=[PRELUDE]
    if journal:
        bodies.append(JOURNAL)
    if journal:
        bodies.append("#define PUT_CHECKED(i,x) do{if(!save(journal,m,i))return REPLAY;m[i]=x;}while(0)")
        bodies.append("#define OPTIONAL_LOG Journal *journal,")
        bodies.append("#define FORWARD_LOG journal,")
    else:
        bodies.append("#define PUT_CHECKED(i,x) m[i]=x")
        bodies.append("#define OPTIONAL_LOG")
        bodies.append("#define FORWARD_LOG")
    for name in sorted(reachable):
        bodies.append(valid[name].prototype()+";")
    for name in sorted(reachable):
        bodies.append(valid[name].source)
    for pos,name in sites.items():
        fn=valid[name]
        args=','.join(f'a[{i}]' for i in range(fn.argc))
        box="Journal buffer;buffer.n=0;" if fn.journal else ""
        ctx=("&buffer," if fn.journal else "0,") if journal else ""
        undo="restore_log(&buffer,m);" if fn.journal else ""
        if fn.lean and not fn.journal:
            # A suffix can start only immediately after an unconditional
            # sequence of new, rooted, zero-initialized scalar arrays.
            for index in sorted(fn.writes):
                undo+=f"{{U p=a[{index-1}];for(U j=m[p];j;j--)m[p+j]=0;}}"
        bodies.append(f'int k{pos}s(U*m,U*a){{{box}Result v=f{fn.key}(m,{ctx}0,{args});'
                      f'if(v.error){{{undo}return 0;}} a[0]=v.value;return 1;}}')
    from b29_nest_backend import compile_regions
    try:
        symbols,blob,_=compile_regions('\n'.join(bodies))
        require(all(0<=symbols.get(f'k{pc}s',-1)<len(blob) for pc in sites))
    except (ValueError,Reject) as exc:
        if os.getenv('KUN_B29_EXPLAIN')=='1':
            print("B-29 chain fallback",exc,file=sys.stderr)
        return {}
    e.hot_blob=blob
    e.hot_emitted=False
    e.stats['hot_array_functions']=len(sites)
    plans={pc:('chain',valid[name],symbols[f'k{pc}s'],None) for pc,name in sites.items()}
    e.hot_tails={pc:x for pc,x in plans.items() if x[1].suffix}
    return {pc:x for pc,x in plans.items() if not x[1].suffix}


def emit(e,pc,target):
    if pc in getattr(e,'direct_leaves',{}):
        return
    suffix=target is None
    if suffix:
        target=pc
        _,fn,offset,_=e.hot_tails[pc]
    else:
        _,fn,offset,_=e.record_plans[target]
    slow=f".Lchain_slow{pc}"
    done=f".Lp{pc+1}"
    put=e.emit
    size=((fn.argc+5)*8+15)&~15
    if suffix:
        put("cmp DWORD PTR [r14],0",f"je {slow}")
    else:
        put(f"cmp r13,{fn.argc}",f"jb {slow}")
    put("cmp r13,49152",f"ja {slow}",
        "cmp DWORD PTR [r14],49152",f"ja {slow}",
        f"cmp QWORD PTR [rbp],{K.FRAME_LIMIT-195*K.FRAME_CELLS}",f"jae {slow}",
        f"sub rsp,{size}", f"mov [rsp+{size-8}],r11",
        f"mov QWORD PTR [rsp],{target+1}",
        f"mov QWORD PTR [rsp+8],{fn.mask(fn.refs)}",
        f"mov QWORD PTR [rsp+16],{0 if fn.journal or fn.lean else fn.mask(fn.writes)}",
        f"mov QWORD PTR [rsp+24],{fn.argc}")
    if suffix: put("mov rcx,[rbp]")
    for i in range(fn.argc):
        if fn.lean and not suffix and i+1 not in fn.refs:
            continue
        source=f"[rbp+rcx*8+{8*(i+1)}]" if suffix else f"[rbx+r13*8-{8*(fn.argc-i)}]"
        put(f"mov rax,{source}",f"mov [rsp+{32+8*i}],rax")
    def service(op):
        put("mov rdi,rbp","mov rsi,rsp",f"mov edx,{op}",
            f"movsxd rax,DWORD PTR [r11+{K.COLLECTION_OFFSET}]","add rax,r11",
            "call rax",f"mov r11,[rsp+{size-8}]")
    service(185 if fn.lean else 180)
    put("test eax,eax",f"jz .Lchain_skip{pc}",
        "mov rdi,rbp","lea rsi,[rsp+32]" if suffix else f"lea rsi,[rbx+r13*8-{8*fn.argc}]",
        f"call .Lchain_blob+{offset}",f"mov r11,[rsp+{size-8}]",
        "test eax,eax",f"jz .Lchain_undo{pc}")
    if not fn.lean:
        service(183)
    else:
        e.stats['lean_chain_sites']+=1
    from b29_records import trace
    if suffix:
        # Match the validated gc_reset, restore caller fp and RET. The
        # arrays remain allocated in KFC and retain their ordinary metadata.
        put("mov rax,[rsp+32]",f"add rsp,{size}","mov [rbx+r13*8],rax","inc r13")
        trace(e,pc,f"suffix {target}")
        put("mov rcx,[rbp]",f"mov rax,[rbp+rcx*8+{8*K.SHADOW}]",
            f"mov [rbp+{8*K.ROOTS}],rax","mov rax,[rbp+rcx*8]","mov [rbp],rax",
            "dec DWORD PTR [r14]","mov eax,DWORD PTR [r14]","jmp QWORD PTR [r14+rax*8+8]")
    else:
        put(f"add rsp,{size}",f"sub r13,{fn.argc-1}")
        trace(e,pc,f"chain {target}")
        put(f"jmp {done}")
    put(f".Lchain_undo{pc}:")
    if fn.lean:
        put("mov DWORD PTR [rsp+4],1")
        service(185)
    else:
        service(181)
    trace(e,pc,f"undo {target}")
    put(f".Lchain_skip{pc}:",f"add rsp,{size}",f"jmp {slow}")
    if not e.hot_emitted:
        e.hot_emitted=True
        put(".balign 64",".Lchain_blob:")
        for j in range(0,len(e.hot_blob),48):
            put(".byte "+','.join(map(str,e.hot_blob[j:j+48])))
    put(slow+":")
    e.stats['hot_array_sites']+=1
