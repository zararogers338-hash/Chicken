"""Loop-invariant keys and conditional reductions over read-only arrays.

Fast paths accept only named, validated Kun helper calls. The first
unsupported operation, control-flow entry or shape disables the rewrite.
"""
from collections import Counter
import kfc_abi as K
from kun_map25 import local, operand


def store(code, p):
    if p+6 <= len(code) and code[p:p+2] == [(18,1),(17,0)] and code[p+2][0]==16 and (
        1 <= code[p+2][1] <= 63 and code[p+3:p+6] == [(21,0),(17,1),(20,0)]):
        return code[p+2][1]


def invariant(c, updates, loop):
    # No allocation or dynamic length is allowed across a fused map update.
    ctr = loop.index
    b = loop.bound
    if b.kind == 'len' or b.inclusive or loop.guarded:
        return
    limit = ('literal' if b.kind == 'imm' else 'local', b.value)
    plan = updates.get(loop.body)
    if not plan:
        return
    end,op,items=plan
    if (op not in (12,13,15,16,18) or ('local',ctr) in items or end!=loop.tail):
        return
    return ('repeat',ctr,limit,op,items)


def scan(c, helpers, loop, internal):
    # A scalar reduction guarded by one or two comparisons on an array
    # element. The only changing state is the induction variable, current
    # element, and one or two independent accumulators.
    def call(pc, name):
        return c[pc][0]==30 and helpers.get(c[pc][1])==name

    def array(pc):
        v=local(c,pc)
        if v and c[pc+4]==(34,0) and call(pc+5,'gc_hold_heap'):
            return v

    if loop.bound.kind != "len" or loop.other_length:
        return
    ctr, a = loop.index, loop.bound.value
    j, stop = loop.body, loop.region.stop
    if array(j)!=a or local(c,j+6)!=ctr or not call(j+10,'hcl_index'):
        return
    op,success=c[j+11]
    if op!=29 or not j+12<=success<stop or c[success]!=(19,0):
        return
    internal[success]+=1
    val=store(c,success+1)
    if not val or val in (ctr,a) or not call(success+7,'gc_reset'):
        return
    p=success+8
    checks=[]
    shortcut=None
    while True:
        p,x=operand(c,p)
        p,y=operand(c,p)
        if (not x or not y or ('local',val) not in (x,y) or
                c[p][0] not in (26,67)):
            return
        compare=c[p][0]
        p+=1
        neg=c[p:p+2]==[(16,0),(26,0)]
        if neg: p+=2
        checks.append((x,y,compare,neg))
        if c[p]!=(34,0):
            break
        if len(checks)>1 or c[p+1][0]!=29 or c[p+2]!=(35,0):
            return
        shortcut=c[p+1][1]
        p+=3
    if shortcut is not None:
        if shortcut!=p: return
        internal[p]+=1
    if c[p]!=(29,loop.tail):
        return
    internal[loop.tail]+=1
    p+=1
    terms=[]
    while p<loop.tail:
        target=local(c,p)
        if not target or target in (ctr,a,val) or any(t[0]==target for t in terms):
            return
        p,value=operand(c,p+4)
        if value is None or c[p][0] not in (62,63) or store(c,p+1)!=target:
            return
        terms.append((target,value,c[p][0]))
        p+=7
        if len(terms)>2: return
        if c[p]==(28,loop.tail):
            internal[loop.tail]+=1
            p+=1
            break
    if p!=loop.tail or not terms:
        return
    return ('scan',a,ctr,val,checks,terms)


def recognize(e, updates, loop):
    internal = Counter()
    from b29_maps import dynamic
    plan = invariant(e.code, updates, loop) or scan(e.code, e.gc_hints, loop, internal)
    if not plan:
        internal.clear()
        plan = dynamic(e, updates, loop, internal)
    if plan and loop.edges_match(e.flow.incoming, internal):
        return loop.region.exit, plan


def emit_loop(e,i,planned):
    end,plan=planned
    slow=f'.Lcount_regular{i}'
    put=e.emit
    def slot(n):
        return f'[rax+{n*8}]'

    put('cmp r13,65467',f'ja {slow}','cmp DWORD PTR [r14],65504',f'ja {slow}',
        'mov rax,[rbp]',f'cmp rax,{K.FRAME_BASE}',f'jb {slow}',f'cmp rax,{K.CALL_LIMIT}',f'jae {slow}',
        'lea rax,[rbp+rax*8]',f'mov rcx,[rbp+{K.offset(K.ROOTS)}]',f'cmp rcx,{K.ROOT_LIMIT-4}',f'ja {slow}',
        f'cmp rcx,[rax+{K.offset(K.SHADOW)}]',f'jne {slow}')
    if plan[0] in ('dynamic','rehash'):
        from b29_maps import emit
        emit(e,plan,slow)
    elif plan[0]=='repeat':
        _,ctr,limit,op,items=plan
        put('lea rsi,[rbx+r13*8]')
        for n,(kind,val) in enumerate((*items,('local',ctr),limit)):
            put('mov rcx,'+(slot(val) if kind=='local' else str(val)),f'mov [rsi+{8*n}],rcx')
        put('mov rdi,rbp',f'mov edx,{op+7}',f'movsxd rax,DWORD PTR [r11+{K.COLLECTION_OFFSET}]','add rax,r11',
            'sub rsp,16','mov [rsp],r11','call rax','mov r11,[rsp]','add rsp,16',
            'test eax,eax',f'jz {slow}','mov rax,[rbp]','mov rcx,[rbx+r13*8+40]',
            f'mov [rbp+rax*8+{ctr*8}],rcx','mov [rbp+8],rcx')
        e.stats['key_loops']+=1
    else:
        _,a,ctr,val,checks,terms=plan
        put(f'mov r10,{slot(a)}',f'cmp r10,{K.FIRST_BLOCK}',f'jb {slow}',f'cmp r10,{K.HEAP_END}',f'jae {slow}',
            f'mov r9,[rbp+{K.offset(K.FRONTIER)}]',f'cmp r9,{K.HEAP_END}',f'jae {slow}','sub r9,r10',f'jbe {slow}',
            'mov rsi,[rbp+r10*8]','cmp rsi,r9',f'jae {slow}',f'mov r8,{slot(ctr)}',
            'cmp r8,rsi',f'jae {slow}',f'lea rdi,[r10-{K.EMPTY_STRING}]',
            f'bt QWORD PTR [rbp+{K.offset(K.BITMAP)}],rdi',f'jnc {slow}',
            f'mov [rbp+rcx*8+{K.offset(K.ROOT_BASE)}],r10',f'mov [rbp+{K.offset(K.HOLD)}],r10','mov [rbp+120],r10',
            'mov [rbp+32],rsi','mov QWORD PTR [rbp+112],0','lea rcx,[rsi-1]','mov [rbp+24],rcx',
            'mov rcx,rdi','shr rdi,6',f'add rdi,{K.BITMAP}',f'mov [rbp+{K.offset(K.BIT_ADDRESS)}],rdi',
            'mov edx,1','shl rdx,cl',f'mov [rbp+{K.offset(K.BIT_POWER)}],rdx',
            'lea r10,[rbp+r10*8+8]')
        regs={ctr:'r8',val:'r9'}
        for (dest,_,_),reg in zip(terms,('rdi','rdx')):
            put(f'mov {reg},{slot(dest)}')
            regs[dest]=reg

        def src(ref):
            kind,v=ref
            return str(v) if kind=='literal' else regs.get(v,slot(v))
        put(f'.Lscan{i}:','mov r9,[r10+r8*8]')
        interval = (len(checks)==2 and checks[0][0]==checks[1][0]==('local',val)
                    and checks[0][1][0]==checks[1][1][0]=='literal'
                    and checks[0][2:]==(67,True) and checks[1][2:]==(67,False)
                    and 0 <= checks[0][1][1]<checks[1][1][1]<(1<<31))
        if interval:
            # A signed half-open range is one unsigned check after subtraction.
            low,high=checks[0][1][1],checks[1][1][1]
            put('mov rcx,r9',f'sub rcx,{low}',f'cmp rcx,{high-low}','sbb rcx,rcx')
        for j,(x,y,op,invert) in enumerate([] if interval else checks):
            cc=('ne' if invert else 'e') if op==26 else ('ge' if invert else 'l')
            if j: put('movq xmm0,rcx')
            put('mov rcx,'+src(x))
            if y[0]=='literal' and y[1]>=1<<31:
                put('movq xmm1,rax',f'mov rax,{y[1]}','cmp rcx,rax','movq rax,xmm1')
            else:
                put('cmp rcx,'+src(y))
            put(f'set{cc} cl','movzx ecx,cl')
            if j: put('movq xmm1,rax','movq rax,xmm0','and rcx,rax','movq rax,xmm1')
        if not interval: put('neg rcx')
        put('movq xmm0,rcx')
        for j,(dest,term,op) in enumerate(terms):
            if j: put('movq rcx,xmm0')
            if term[0]=='literal' and term[1]>=1<<31:
                put('movq xmm1,rax',f'mov rax,{term[1]}','and rcx,rax','movq rax,xmm1')
            else:
                put('and rcx,'+src(term))
            put(('add ' if op==62 else 'sub ')+regs[dest]+',rcx','jo .Lvm80')
        put('inc r8','cmp r8,rsi',f'jb .Lscan{i}')
        for n,reg in regs.items():
            put(f'mov {slot(n)},{reg}')
        put('mov [rbp+8],r8')
        e.exits.add(80)
        e.stats['filter_loops']+=1
    put(f'jmp .Lp{end}',slow+':')
