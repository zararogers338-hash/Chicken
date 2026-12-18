"""P17 call-site feedback and tiers for closed interfaces and closures.
Generate bounded postfix IR only for proven, allocation-free leaf arms.
All constants in the descriptor are validated compiler output."""
import os
import kfc_abi as K

LIMIT=256
ARITH={'ADD':21,'SUB':22,'MUL':23,'XOR':61,'IADD':62,'ISUB':63,'IMUL':64}

def enable(e,runtime):
    e.ic_mode=os.getenv('KUN_B29_TIER','auto') if K.TIER_MARKER in runtime else 'off'
    if e.ic_mode not in ('auto','feedback'):e.ic_mode='off'
    e.ic_trace=os.getenv('KUN_TIER_TRACE')=='1'
    e.ic_count=0

def new_site(e,pc):
    slot=e.ic_count
    if slot>=LIMIT:
        e.emit('mov esi,-1')
        return
    e.ic_count+=1
    e.emit(f'mov esi,{slot}',f'mov r8d,{pc}')
    e.stats['ic_sites']+=1

def postfix(seq):
    if not seq:return []
    out=[];seen=set()
    def visit(node,limit):
        if len(out)>=48:raise ValueError()
        kind,a=node[:2]
        if kind=='temp':
            if not 0<=a<limit or a in seen:raise ValueError()
            seen.add(a)
            visit(seq[a],a)
        elif kind=='field':out.append((3,a))
        elif kind=='arg' and a:out.append((2,a))
        elif kind=='lit':out.append((1,a))
        elif kind in ARITH:
            visit(a,limit);visit(node[2],limit);out.append((ARITH[kind],0))
        else:raise ValueError()
    try:visit(seq[-1],len(seq)-1)
    except (ValueError,IndexError,RecursionError):return []
    if len(seen)!=len(seq)-1 or len(out)>48:return []
    live=0
    for op,_ in out:
        live+=1 if op<=3 else -1
        if not 1<=live<=3:return []
    return out if live==1 else []

def branch(e,prefix,labels,slow,n=0,plans=None):
    """RAX is a validated enum and RDX its length. R8 holds source PC,
    ESI the site slot. Cache targets cannot be populated by the guest."""
    put=e.emit
    cold=prefix+'_cold'
    observe=prefix+'_observe'
    desc=prefix+'_plan'
    hot=prefix+'_hot'
    flags=int(e.ic_trace)+2*int(e.ic_mode=='auto' and bool(n))
    put(f'cmp rdx,{len(labels)+1}',f'jne {slow}',
        'mov rcx,[rbp+rax*8+8]',f'cmp rcx,{len(labels)}',f'jae {slow}','inc ecx',
        'cmp esi,256',f'jae {cold}',
        f'movsxd rdx,DWORD PTR [r11+{K.IC_OFFSET}]','shl rsi,8','add rsi,rdx','add rsi,r11',
        'cmp DWORD PTR [rsi],5',f'je {cold}')
    width=min(4,len(labels))
    for i in range(width):
        put(f'cmp ecx,DWORD PTR [rsi+{16+4*i}]',f'je {prefix}_way{i}')
    put('jmp '+observe)
    for i in range(width):
        pos=32+8*i
        put(f'{prefix}_way{i}:',f'inc QWORD PTR [rsi+{pos}]')
        if n:
            put(f'cmp QWORD PTR [rsi+{pos}],32',f'je {observe}')
        if e.ic_trace:
            put(f'cmp QWORD PTR [rsi+{pos}],64',f'je {observe}')
        if n:put(f'lea r8,[rsi+{128+32*i}]')
        put(f'jmp QWORD PTR [rsi+{64+8*i}]')
    put(observe+':','push r9','push r10','push r11','push rdi','push rax','push rcx',
        'mov rdi,rsi',f'lea rsi,[rip+{desc}]','mov edx,ecx','mov ecx,r8d',
        f'movsxd rax,DWORD PTR [r11+{K.OBSERVE_OFFSET}]','add rax,r11','call rax',
        'pop rcx','pop rax','pop rdi','pop r11','pop r10','pop r9')
    # A miss, a threshold crossing, or a megamorphic site goes through
    # the original branch table. A new entry is used from the next hit.
    put(cold+':','dec ecx',f'lea rsi,[rip+{prefix}_cases]',
        'movsxd rdx,DWORD PTR [rsi+rcx*4]','add rdx,rsi','jmp rdx',
        '.balign 4',prefix+'_cases:')
    for label in labels:put(f'.long {label}-{prefix}_cases')
    put('.balign 8',desc+':',f'.long {n},{len(labels)}',
        f'.long {hot}-{desc}' if n else '.long 0',f'.long {flags}')
    for i,label in enumerate(labels):
        ops=[]
        if plans and flags&2:
            plan=plans[i]
            if isinstance(plan,dict):
                ops=plan['ir']
                e.stats['jit_extended']+=1
            else:ops=postfix(plan)
        if ops:e.stats['jit_candidates']+=1
        put(f'.long {label}-{desc},{len(ops)}')
        for op,x in ops:put(f'.long {op},{x}')
        if len(ops)<48:put(f'.zero {8*(48-len(ops))}')
    if n:
        from b29_dispatch import record
        put(hot+':','add rax,rcx','mov rax,[rbp+rax*8+8]')
        record(put,slow)
        # A kernel is a local leaf with no calls. It uses only RAX/RCX/RDX.
        # A failed check jumps to the unmodified CHV1 operation with the
        # original arguments, root table and caller frame still intact.
        # Cache only integer handles after both records were checked.
        # They do not keep objects alive. A GC or a different tag invalidates
        # the shortcut before it can touch the cached payload.
        put(f'mov rdx,[rbx+r13*8-{8*n}]','mov [r8],rdx','mov [r8+8],rax',
            f'mov rdx,[rbp+{8*K.CYCLES}]','mov [r8+16],rdx',
            prefix+'_invoke:', 'lea rsi,[rbp+rax*8+8]','call QWORD PTR [r8+24]',
            'test edx,edx',f'jz {slow}',
            f'mov [rbx+r13*8-{8*n}],rax')
        if n>1:put(f'sub r13,{n-1}')
        put('jmp r10')


def memo(e,prefix,n,ways):
    # A property of closed union wrappers: a live receiver has a fixed tag
    # and a single payload field at 2+tag. Never cache the result or its
    # field values. Repeat the full checks on address reuse or collection.
    cold=prefix+'_miss'
    put=e.emit
    put('cmp esi,256',f'jae {cold}',f'movsxd rdx,DWORD PTR [r11+{K.IC_OFFSET}]',
        'mov ecx,esi','shl rcx,8','add rdx,rcx','add rdx,r11',
        'cmp DWORD PTR [rdx],5',f'jae {cold}','test rax,rax',f'jz {cold}')
    for i in range(ways):
        put(f'cmp [rdx+{128+i*32}],rax',f'je {prefix}_memo{i}')
    put('jmp '+cold)
    for i in range(ways):
        put(f'{prefix}_memo{i}:',
            f'mov rcx,[rbp+{8*K.CYCLES}]',f'cmp [rdx+{144+i*32}],rcx',f'jne {cold}',
            f'mov rcx,[rbp+rax*8+8]',f'cmp rcx,24',f'jae {cold}','inc ecx',
            f'cmp [rdx+{16+4*i}],ecx',f'jne {cold}',
            'add rcx,rax','mov rcx,[rbp+rcx*8+8]',f'cmp rcx,[rdx+{136+32*i}]',f'jne {cold}')
        # Tracing samples hits 32 and 64 via the normal observer.
        if e.ic_trace:
            put(f'cmp QWORD PTR [rdx+{32+8*i}],64',f'jb {cold}')
        put(f'inc QWORD PTR [rdx+{32+8*i}]',f'lea r8,[rdx+{128+i*32}]',
            'mov rax,rcx','jmp '+prefix+'_invoke')
    put(cold+':')

# P18. Extract the original instruction order, including locals with
# multiple uses. A local definition is evaluated once, even if unused.
EXTRA={'DIV':24,'MOD':25,'EQ':26,'LT':27,'IDIV':65,'IMOD':66,'ILT':67,
       'FADD':69,'FSUB':70,'FMUL':71,'FDIV':72,'FLT':73,'FEQ':74}
ALL={**ARITH,**EXTRA}

def linear(unit,method):
    import kun_opt as opt
    from b29_dispatch import HOLD
    n=unit.count
    if not 1<=n<=10 or unit.refs!=({0} if method else set()):return []
    body=unit.code
    if len(body)>240:return []
    local={};tokens=[];live=0;i=0
    while i<len(body):
        ins=body[i]
        slot=opt.slot_read(body,i)
        target=opt.slot_write(body,i)
        if slot:
            i+=4
            if method and slot==1:
                if [x.asm() for x in body[i:i+2]]!=HOLD:return []
                i+=2
                if i+2>len(body) or body[i].op!='LIT' or not 0<=body[i].arg<63 or body[i+1].asm()!='CALL arr_get':return []
                tokens.append((3,body[i].arg));i+=2
            elif slot<=n:tokens.append((2 if method else 6,slot-1))
            elif slot in local:tokens.append((5,local[slot]))
            else:return []
            live+=1
        elif target:
            if target<=n or target in local or len(local)>=12 or live!=1:return []
            local[target]=len(local)
            tokens.append((4,local[target]));live=0;i+=6
        elif ins.op=='LIT':
            tokens.append((1,ins.arg));live+=1;i+=1
        elif ins.asm()=='CALL gc_reset':i+=1
        elif ins.op in ALL and live>=2:
            tokens.append((ALL[ins.op],0));live-=1;i+=1
        else:return []
        if live>20 or len(tokens)>48:return []
    return tokens if live==1 else []

def prepare_direct(e,raw):
    import kun_opt as opt
    import b29_records as rec
    e.pure18={}
    if (getattr(e,'ic_mode','off')!='auto' or e.linked_kun or e.flow.tape
        or os.getenv('KUN_B29_DIRECT')=='off' or not e.b29 or not e.gc_hints):return
    pc=0;positions={}
    for block in e.graph.blocks:
        for label in block.labels:positions[label]=pc
        pc+=len(block.code)
    if pc+1!=len(e.code):return
    units=checked_units(raw,rec.bodies(raw))
    for name,unit in units.items():
        if name not in positions or unit.refs:continue
        try:ops=linear(unit,False)
        except (IndexError,KeyError,ValueError):continue
        if not ops or not any(k>6 for k,v in ops):continue
        addr=positions[name]
        if addr in e.gc_hints or addr in e.hints or addr in e.builtins14:continue
        e.pure18[addr]=(unit.count,ops)

def emit_direct(e,pc,target):
    # Monomorphic direct leaf, no receiver object or cached result.
    # On an error restore the native stack, keep all arguments and execute
    # the baseline call so the original operation diagnoses the error.
    from b29_dispatch import guard
    if e.ic_count>=LIMIT or e.stats['jit_direct']>=64:return
    n,ops=e.pure18[target]
    slot=e.ic_count;e.ic_count+=1
    e.stats['jit_direct']+=1;e.stats['jit_candidates']+=1
    p=f'.Ldirect18_{pc}';cold=p+'_cold';observe=p+'_observe';hot=p+'_hot'
    put=e.emit
    put(f'cmp r13,{n}',f'jb {cold}')
    guard(put,cold)
    put(f'movsxd rsi,DWORD PTR [r11+{K.IC_OFFSET}]',f'lea rsi,[rsi+r11+{slot*256}]',
        'cmp DWORD PTR [rsi],0',f'je {observe}','inc QWORD PTR [rsi+32]',
        'cmp QWORD PTR [rsi+32],32',f'je {observe}')
    if e.ic_trace:put('cmp QWORD PTR [rsi+32],64',f'je {observe}')
    put('mov rax,[rsi+96]','test rax,rax',f'jz {cold}',hot+':','call rax',
        'test edx,edx',f'jz {cold}',f'mov [rbx+r13*8-{8*n}],rax')
    if n>1:put(f'sub r13,{n-1}')
    put(f'jmp .Lp{pc+1}',observe+':','push rdi','push r11','mov rdi,rsi',
        f'lea rsi,[rip+{p}_plan]','mov edx,1',f'mov ecx,{pc}',
        f'movsxd rax,DWORD PTR [r11+{K.OBSERVE_OFFSET}]','add rax,r11','call rax',
        'pop r11','pop rdi',f'jmp {cold}','.balign 8',p+'_plan:',
        f'.long {n},1,{hot}-{p}_plan,{6+int(e.ic_trace)}',f'.long {cold}-{p}_plan,{len(ops)}')
    for k,v in ops:put(f'.long {k},{v}')
    if len(ops)<48:put(f'.zero {8*(48-len(ops))}')
    put(cold+':')
def checked_units(raw,units):
    """Recognize explicit zero-divisor exits in a one-return Kun leaf.
    Join only the successful edge. JIT guards replay the complete baseline
    on faults, including calls to the source position diagnostic helper."""
    import kun_opt as opt
    import b29_records as rec
    blocks=opt.parse(raw)
    for h,head in enumerate(blocks[:-2]):
        if len(head.labels)!=1 or head.labels[0] in units:continue
        name=head.labels[0]
        if not (name.startswith('f') and name[1:].isdigit() and head.last_op()=='JZ'
                and 0<head.code[0].pos.row<1000000 and tuple(x.asm() for x in head.code[:-1])==opt._GUARD):continue
        err,start=blocks[h+1:h+3]
        if err.labels or err.last_op()!='JMP' or err.code[-1].arg!='hcl_msg311' or start.labels!=[head.code[-1].arg]:continue
        if tuple(x.asm() for x in start.code[:len(opt._ENTER_FRAME)])!=opt._ENTER_FRAME:continue
        code=start.code[len(opt._ENTER_FRAME):]
        n=opt.slot_write(code,0)
        if not 1<=n<=10:continue
        refs=set();i=0
        for k in range(n,0,-1):
            if opt.slot_write(code,i)!=k:break
            i+=6
            if [x.asm() for x in code[i:i+2]]==[f'LIT {1<<(k-1)}','CALL gc_local']:
                refs.add(k-1);i+=2
        else:
            seq=code[i:];idx=h+2
            while len(seq)>=4 and len(seq)<=240 and seq[-1].op=='JZ' and idx+2<len(blocks):
                fail,ok=blocks[idx+1:idx+3]
                if fail.labels or fail.last_op()!='JMP' or ok.labels!=[seq[-1].arg] or not ok.code:break
                if [x.asm() for x in seq[-4:-1]]!=['DUP','LIT 0','EQ']:break
                ec={'DIV':303,'IDIV':303,'MOD':304,'IMOD':304}.get(ok.code[0].op)
                if not ec or fail.code[0].asm()!=f'CALL hcl_e{ec}' or fail.code[-1].arg!=f'hcl_msg{ec}':break
                seq=seq[:-4]+ok.code;idx+=2
            if tuple(x.asm() for x in seq[-len(opt._LEAVE):])==opt._LEAVE:
                units[name]=rec.Body(n,refs,seq[:-len(opt._LEAVE)])
    return units

