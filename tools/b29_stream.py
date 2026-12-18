"""B-29: lower guarded, ordered array loops to x86-64.

The recognizer accepts CHV1 records only. All incoming edges are checked.
It does not depend on source names, array lengths, radices or test data.
"""
from collections import Counter
from dataclasses import dataclass
import os
import kfc_abi as K
import b29_memory as M

from kun_map25 import local
from kun_count271 import store

OPS = {62: "add", 63: "sub", 64: "mul", 65: "div", 66: "rem",
       21: "uadd", 22: "usub", 23: "umul", 61: "xor"}
ALU = {"add":"add", "sub":"sub", "mul":"imul", "uadd":"add",
       "usub":"sub", "umul":"imul", "xor":"xor"}
VARS = ("r10", "rcx", "r12", "r13", "r14", "r15", "rbx")
SAVE = ("r12","r13","r14","r15","rbx")


@dataclass
class Plan:
    end: int
    index: int
    limit: tuple
    arrays: list
    writes: list
    sequence: list
    divisors: list
    roots: dict
    last_hold: int
    last_index: int
    inclusive: bool = False
    second: int = 0
    second_limit: tuple | None = None
    bounds: tuple = ()
    last_cursor: int = 0
    other_length: int = 0
    memory: M.Memory | None = None
    trim: int = 0


def recognize(e, region, loop):
    start, stop = region.head, region.stop
    edges = e.flow.incoming
    c=e.code
    targets=Counter()
    def call(i,name):
        return c[i][0]==30 and e.gc_hints.get(c[i][1])==name
    def held(i):
        return c[i]==(34,0) and call(i+1,'gc_hold_heap')
    def jump(i):
        op,dst=c[i]
        if op!=29 or not i<dst<=stop:
            raise ValueError("not a forward check")
        targets[dst]+=1
        return dst

    second=0
    second_limit=None
    ranges=[]
    last_cursor=0
    moved=set()
    if loop:
        index = loop.index
        p, end = loop.body, loop.tail
        limit = (loop.bound.kind, loop.bound.value)
        limit_slot = limit[1] if limit[0] == 'var' else 0
        limit_len = limit[1] if limit[0] == 'len' else 0
    else:
        # A different control-flow form. Two cursors advance conditionally.
        # The body verifier below checks that all reads precede any advance.
        from kun_map25 import operand
        index = local(c,start)
        p, a = operand(c,start+4)
        if not index or not a or c[p:p+2] != [(67,0),(34,0)] or c[p+3] != (35,0):
            return
        last = jump(p+2)
        second = local(c,p+4)
        if not second or second == index:
            return
        p,b = operand(c,p+8)
        if not b or last!=p+1 or c[p:p+2]!=[(67,0),(29,stop+1)]:
            return
        def convert(x):
            return ('var' if x[0]=='local' else 'imm',x[1])
        limit, second_limit = convert(a), convert(b)
        limit_slot = limit[1] if limit[0]=='var' else 0
        limit_len = 0
        end = stop
        p += 2

    stack=[]
    sequence=[]
    arrays=[]
    writes=[]
    divisors=[]
    roots={}
    depth=0
    last_hold=last_index=0
    reads=0
    windows = loop is not None and os.getenv("KUN_B29_WINDOWS")!="off"
    memory = M.Memory({})
    pending = None
    # Only forward edges that meet again with an empty operand stack are
    # accepted. Conditional regions may update scalars, never roots or arrays.
    joins=set()
    seen_joins=set()
    def join(at):
        if at in joins:
            if stack or depth:
                raise ValueError("unbalanced branch")
            sequence.append(('label',at,('imm',0)))
            seen_joins.add(at)
    while p<end:
        join(p)
        op,arg=c[p]
        slot=local(c,p)
        dest=store(c,p)
        if slot:
            p+=4
            if held(p):
                if joins-seen_joins:
                    return
                stack.append(('base',slot))
                if slot not in arrays:
                    arrays.append(slot)
                roots[depth]=slot
                last_hold=slot
                depth+=1
                p+=2
            else:
                stack.append(('var',slot))
        elif dest:
            if len(stack)!=1 or stack[0][0]=='base':
                return
            value=stack.pop()
            if second and dest in (index,second):
                if value not in (('add',('var',dest),('imm',1)),('add',('imm',1),('var',dest))):
                    return
                moved.add(dest)
            sequence.append(('set',dest,value))
            if dest not in writes:
                writes.append(dest)
            p+=6
        elif (op,arg)==(17,1) and p>=start+6 and sequence and sequence[-1][0]=='set' and store(c,p-6)==sequence[-1][1]:
            # kun_opt.local_forward reads the just-written value from scratch 1.
            stack.append(('var',sequence[-1][1]))
            p+=1
        elif op==16:
            stack.append(('imm',arg))
            p+=1
        elif c[p:p+3]==[(34,0),(16,0),(26,0)] and stack:
            # High level division guard. A nonpositive divisor takes the
            # complete original path including the source-specific error.
            p=jump(p+3)
            if c[p][0] not in (65,66):
                return
        elif op==34 and stack and stack[-1][0] in ('var','imm'):
            stack.append(stack[-1])
            p+=1
        elif op in (67,26) and len(stack)==2 and (not depth or windows):
            right,left=stack.pop(),stack.pop()
            if any(t[0] not in ('imm','var','get','at') for t in (left,right)):
                return
            p+=1
            invert=False
            while c[p:p+2]==[(16,0),(26,0)]:
                invert=not invert
                p+=2
            comparison=(('ge' if invert else 'l') if op==67 else
                        ('ne' if invert else 'e'))
            predicate=(comparison,left,right)
            # Recognize a two-way short circuit. The right arm must consist
            # entirely of guarded, idempotent loads and a simple comparison.
            if windows and c[p] == (34,0) and c[p+2] == (35,0):
                if pending is not None:
                    return
                pending = (jump(p+1),predicate,len(sequence))
                p += 3
                continue
            if pending is not None:
                dest, lhs, mark = pending
                if p != dest or mark != len(sequence):
                    return
                predicate = ('all',lhs,predicate)
                pending = None
            if depth:
                if not call(p,'gc_reset'):
                    return
                p+=1
                depth=0
            target=jump(p)
            if target>end or target<=p+1:
                return
            # Exit with a literal code is a terminal path, never a claim
            # that the predicate is false. Keep the original HALTV sequence.
            if (target==p+3 and c[p+1][0]==16 and c[p+2]==(44,0)):
                sequence.append(('exit_if',p+1,predicate))
                p=target
            else:
                sequence.append(('false',target,predicate))
                joins.add(target)
                p+=1
        elif op==28 and not stack and not depth and p+1 in joins and p<arg<=end:
            targets[arg]+=1
            sequence.append(('goto',arg,('imm',0)))
            joins.add(arg)
            p+=1
        elif op in OPS and len(stack)>=2:
            b,a=stack.pop(),stack.pop()
            if 'base' in (a[0],b[0]):
                return
            if op in (65,66):
                if b[0] not in ('var','imm') or (b[0]=='imm' and not 0<b[1]<1<<31):
                    return
                if b not in divisors:
                    divisors.append(b)
            stack.append((OPS[op],a,b))
            p+=1
        elif call(p,'gc_reset'):
            if stack:
                return
            depth=0
            p+=1
        elif call(p,'hcl_index') or (c[p]==(18,5) and call(p+1,'hcl_index')):
            writing=c[p]==(18,5)
            if writing:
                if len(stack)!=3 or stack[-1][0]=='base':
                    return
                value=stack.pop()
                p+=1
            if len(stack)<2:
                return
            idx=stack.pop()
            offset=0
            if idx!=('var',index) and not (second and idx==('var',second)):
                if not windows:
                    return
                offset = M.displacement(idx,index)
            if second and (writing or moved):
                return
            last_cursor=idx[1] if second else index
            receiver=stack.pop()
            if receiver[0]!='base':
                return
            last_index=receiver[1]
            if windows:
                memory.record(last_index,offset,writing)
            p=jump(p+1)
            if writing:
                if c[p:p+2]!=[(17,5),(20,0)]:
                    return
                if offset:
                    sequence.append(('put_at',(last_index,offset),value))
                else:
                    sequence.append(('put',last_index,value))
                p+=2
            else:
                if c[p]!=(19,0):
                    return
                if second:
                    ranges.append((last_index,last_cursor))
                if offset:
                    stack.append(('at',(last_index,offset)))
                else:
                    stack.append(('get2' if last_cursor==second else 'get',last_index))
                reads+=1
                p+=1
        else:
            return
        if len(stack)>5 or depth>16:
            return
    join(end)
    if (pending is not None or p!=end or stack or depth or joins!=seen_joins or not reads or
            len(arrays)>6 or len(writes)>24):
        return
    if not sequence or len(sequence)>48 or (not divisors and len(sequence)<2 and not memory.shifted):
        return
    # No store may invalidate a hoisted limit, address or divisor.
    forbidden={index,*writes}
    if second:
        if (moved!={index,second} or {x[1] for x in ranges}!=moved or
                (second_limit[0]=='var' and second_limit[1] in forbidden) or
                len(writes)>7 or len(arrays)>2 or divisors):
            return
        writes.remove(index)
    if (index in writes or limit_slot in forbidden or forbidden.intersection(arrays)
            or (limit_len and limit_len not in arrays)
            or any(d[0]=='var' and d[1] in forbidden for d in divisors)):
        return
    if loop and not loop.edges_match(edges, targets):
        return
    if not loop and any(edges[k]!=targets[k] for k in range(start+1,stop+1)):
        return
    if limit_len:
        roots[0]=last_hold=limit_len
    if loop and loop.other_length:
        if loop.other_length not in arrays:
            return
        # At loop exit, the first comparison fails and the second hold is
        # skipped. Reserve its stack capacity, but leave exit scratch intact.
    if windows:
        if set(arrays) != memory.ranges.keys():
            return
        # The old quotient/remainder optimization assumes an unmodified
        # straight-line zero-offset load. Keep its exact original producers.
        if not divisors and os.getenv("KUN_B29_MEMORY") != "off":
            sequence = memory.forward(sequence)
    return Plan(stop+1,index,limit,arrays,writes,sequence,divisors,roots,last_hold,last_index,
                inclusive=bool(loop and loop.bound.inclusive),
                memory=memory if windows else None, trim=loop.bound.trim if loop else 0,
                other_length=loop.other_length if loop else 0,
                second=second,second_limit=second_limit,bounds=tuple(ranges),last_cursor=last_cursor)


def fuse(sequence):
    # x - (x / y) * y is the signed remainder after successful division.
    # Keep the original division and ordered stores. A changed operand or
    # any intervening write to an indexed source invalidates the proof.
    matched={}
    used=set()
    for i,(kind,dest,expr) in enumerate(sequence):
        if expr[0]!='div' or expr[1][0]!='var':
            continue
        x,y=expr[1:]
        quotient=('var',dest) if kind=='set' else ('get',dest)
        if quotient==x:
            continue
        for j in range(i+1,len(sequence)):
            write,k,z=sequence[j]
            if write not in ('put','set'):
                break
            direct=(z==('rem',x,y))
            product=(z[0]=='sub' and z[1]==x and
                     z[2] in (('mul',quotient,y),('mul',y,quotient)))
            if j not in used and (direct or product):
                if len(matched)<4:
                    matched[i]=j
                    used.add(j)
                break
            if ((write=='set' and ('var',k) in (x,quotient)) or
                    (kind=='put' and write=='put')):
                break
    return matched


def paths(sequence,index,second):
    """Facts at joins of a forward-only branch DAG. A cursor bound which
    was true at the header stays true along paths that leave it untouched.
    The final slot-1 store is observable, earlier overwritten ones are not.
    """
    labels={k:i for i,(kind,k,_) in enumerate(sequence) if kind=='label'}
    jumps={i:labels[k] for i,(kind,k,_) in enumerate(sequence) if kind in ('goto','false')}
    end=len(sequence)
    trailing=end
    while trailing and sequence[trailing-1][0]=='label':
        trailing-=1
    next_write=[False]*(end+1)
    for i in reversed(range(end)):
        kind=sequence[i][0]
        if kind=='set':
            next_write[i]=True
        elif kind=='goto':
            next_write[i]=next_write[jumps[i]]
        elif kind=='false':
            next_write[i]=next_write[i+1] and next_write[jumps[i]]
        else:
            next_write[i]=next_write[i+1]
    needed={i for i in range(end) if not next_write[i+1]}
    changes=[set() for _ in range(end+1)]
    short={}
    for i,(kind,k,x) in enumerate(sequence):
        moved=set(changes[i])
        if kind=='set' and k in (index,second):
            moved.add(k)
        if i in jumps:
            changes[jumps[i]].update(moved)
            if kind=='goto':
                if jumps[i]>=trailing and len(moved)==1:
                    short[i]=next(iter(moved))
                continue
        changes[i+1].update(moved)
    return needed,short


def emit_loop(e,start,plan):
    put=e.emit
    slow=f'.Lst_slow{start}'
    body=f'.Lst_body{start}'
    overflow=f'.Lst_overflow{start}'
    arrays=dict(zip(plan.arrays,('r8','r9','r10','r12','r13','r14')))
    # Reserve addresses first. Give frequently used scalars the remaining
    # registers. Other assignments use their own, already checked frame cell.
    free=[reg for reg in VARS if reg not in arrays.values()]
    weights=Counter()
    def frequency(x):
        if x[0]=='var':
            weights[x[1]]+=1
        elif len(x)==3:
            frequency(x[1])
            frequency(x[2])
    for kind,k,x in plan.sequence:
        frequency(x)
    order=plan.writes
    if len(order)>len(free):
        order=sorted(order,key=lambda k:-weights[k])
    slots=dict(zip(order,free))
    saved_arrays=[r for r in SAVE if r in arrays.values()]
    for r in saved_arrays:
        put(f'movq xmm{8+SAVE.index(r)},{r}')
    e.stats['spilled_locals']+=len(plan.writes)-len(slots)
    e.stats['multi_arrays']+=int(len(plan.arrays)>2)
    def frame(slot):
        return f'[rsi+{slot*8}]'
    def local_value(slot):
        return 'rdi' if slot==plan.index else slots.get(slot,frame(slot))
    def leaf(v):
        kind,n=v
        if kind=='var':
            return local_value(n)
        if kind=='get':
            return f'[{arrays[n]}+rdi*8]'
        if kind=='at':
            return M.address(arrays[n[0]],n[1])
        if kind=='get2':
            return f'[{arrays[n]}+{slots[plan.second]}*8]'
        if kind=='len':
            return f'[{arrays[n]}-8]'
        assert kind=='imm'
        return str(n)
    def restore():
        for reg in SAVE:
            if reg in slots.values() or reg in saved_arrays:
                put(f'movq {reg},xmm{8+SAVE.index(reg)}')

    # Guard all exceptional paths before the first store. An empty range
    # or an invalid array must still take the original control flow.
    put('cmp r13,65408',f'ja {slow}', 'cmp DWORD PTR [r14],65504',f'ja {slow}',
        'mov rsi,[rbp]',f'cmp rsi,{K.FRAME_BASE}',f'jb {slow}',f'cmp rsi,{K.CALL_LIMIT}',f'jae {slow}',
        'lea rsi,[rbp+rsi*8]',f'mov rax,[rbp+{K.offset(K.ROOTS)}]',
        f'cmp rax,{K.ROOT_LIMIT-max(2 if plan.other_length else 0,len(plan.roots))}',f'ja {slow}',
        f'cmp rax,[rsi+{K.offset(K.SHADOW)}]',f'jne {slow}',f'mov rdi,{frame(plan.index)}',
        'test rdi,rdi',f'js {slow}',
        f'cmp QWORD PTR [rbp+{K.offset(K.FRONTIER)}],{K.HEAP_END}',f'jae {slow}')
    for item in plan.divisors:
        if item[0]=='var':
            put(f'cmp QWORD PTR {frame(item[1])},0',f'jle {slow}')
    # Only dereference a length after checking address, liveness and the
    # bitmap power table. Other arrays may alias; never reorder their stores.
    written_arrays={k if op=="put" else k[0] for op,k,_ in plan.sequence
                    if op in ("put","put_at")}
    for slot,reg in arrays.items():
        put(f'mov {reg},{frame(slot)}',f'cmp {reg},{K.FIRST_BLOCK}',f'jb {slow}',
            f'mov rax,[rbp+{K.offset(K.FRONTIER)}]',f'sub rax,{reg}',f'jbe {slow}',
            f'cmp [rbp+{reg}*8],rax',f'jae {slow}',
            f'lea rdx,[{reg}-{K.EMPTY_STRING}]','mov rcx,rdx','and ecx,63',
            'shr rdx,6',f'add rdx,{K.BITMAP}','mov eax,1','shl rax,cl',
            f'cmp [rbp+rcx*8+{K.offset(K.POWERS)}],rax',f'jne {slow}',
            'test [rbp+rdx*8],rax',f'jz {slow}',
            f'lea {reg},[rbp+{reg}*8+8]')
        if e.kfc3 and slot in written_arrays:
            # reg points to the first payload word. Reject reference stores
            # in bulk code, including shifted and aliased destinations.
            put(f'cmp QWORD PTR [{reg}-40],1', f'jne {slow}')
    put('mov rax,'+leaf(plan.limit))
    if plan.inclusive:
        put('add rax,1',f'jo {slow}')
    if plan.trim:
        put('mov rdx,rax','shr rdx,32',f'jnz {slow}',f'sub rax,{plan.trim}')
    put('cmp rdi,rax',f'jge {slow}')
    if plan.second:
        put('mov rdx,'+leaf(plan.second_limit),f'mov rcx,{frame(plan.second)}',
            'test rcx,rcx',f'js {slow}','cmp rcx,rdx',f'jge {slow}')
        for array,cursor in plan.bounds:
            cap='rax' if cursor==plan.index else 'rdx'
            put(f'cmp {cap},[{arrays[array]}-8]',f'ja {slow}')
        e.stats['cursor_loops']+=1
    elif plan.memory:
        mem = plan.memory
        if mem.shifted or plan.trim:
            # Validate the complete index interval before the first effect.
            # This guard also bounds checked arithmetic at the exit test.
            put('mov rdx,rax','shr rdx,32',f'jnz {slow}')
            e.stats['window_loops']+=1
        # A second header comparison is an independent exit condition.
        # b[i-1] can be in bounds even when i < len(b) is already false.
        if plan.other_length:
            put(f'cmp rax,[{arrays[plan.other_length]}-8]', f'ja {slow}')
        mem.check(put,arrays,slow)
        e.stats['memory_accesses']+=mem.accesses
        e.stats['memory_versions']+=mem.versions
        e.stats['forwarded_loads']+=mem.reused
        e.stats['read_only_loops']+=int(mem.read_only)
    else:
        for reg in arrays.values():
            put(f'cmp rax,[{reg}-8]',f'ja {slow}')
    # The checked body cannot allocate or observe KFC scratch. Preserve the
    # final scratch values of gc_hold_heap, hcl_index and gc_reset once.
    last = (plan.memory.last_delta if plan.memory else 0) - 1
    put(f'lea rcx,[rax{last:+d}]','mov [rbp+24],rcx',f'mov rdx,[rbp+{K.offset(K.ROOTS)}]')
    for i,slot in plan.roots.items():
        put(f'mov rcx,{frame(slot)}',f'mov [rbp+rdx*8+{K.offset(K.ROOT_BASE+i)}],rcx')
    put(f'mov rcx,{frame(plan.last_hold)}',f'mov [rbp+{K.offset(K.HOLD)}],rcx',
        'mov QWORD PTR [rbp+112],0',f'mov rcx,{frame(plan.last_index)}',
        'mov [rbp+120],rcx','mov rax,[rbp+rcx*8]','mov [rbp+32],rax',
        f'sub rcx,{K.EMPTY_STRING}','mov rax,rcx','shr rax,6',f'add rax,{K.BITMAP}',f'mov [rbp+{K.offset(K.BIT_ADDRESS)}],rax',
        'mov eax,1','shl rax,cl',f'mov [rbp+{K.offset(K.BIT_POWER)}],rax')
    for slot,reg in slots.items():
        if reg in SAVE:
            put(f'movq xmm{8+SAVE.index(reg)},{reg}')
        put(f'mov {reg},{frame(slot)}')

    # For 1 < d <= INT64_MAX use m = ceil(2**64/d). For x >= 0,
    # high(x*m) is floor(x/d) or one too large: the additive error before
    # flooring is < x/2**64 <= 1/2. The tentative remainder lies in
    # [-d, d-1], so its sign is exact even with modular intermediate
    # products. Correct a negative remainder once. For d==1 the stored
    # multiplier wraps to zero, yielding x unchanged and remainder zero.
    # Never turn a negative dividend into an unsigned division.
    direct = {stmt[2][2] for stmt in plan.sequence
              if stmt[2][0] in ('div','rem') and stmt[2][1][0]=='var'}
    magic = {d:14+n for n,d in enumerate(plan.divisors[:2]) if d[0]=='var' and d in direct}
    if os.environ.get('KUN_B29_RECIPROCAL')=='off':
        magic = {}
    for d,no in magic.items():
        put('mov rax,-1','xor edx,edx','div QWORD PTR '+leaf(d),
            'inc rax',f'movq xmm{no},rax')

    def evaluate(expr,depth=0):
        # RAX is the expression accumulator; RDX is reserved for idiv.
        # Temporaries from nested left subtrees use XMM0..3 as bit storage.
        if len(expr)==2:
            put('mov rax,'+leaf(expr))
            return
        op,x,y=expr
        if op in ('div','rem'):
            evaluate(x,depth)
            if y in magic and x[0]=='var':
                e.stats['reciprocal_sites']+=1
                den=leaf(y)
                put('test rax,rax','js 7f',f'movq rdx,xmm{magic[y]}','test rdx,rdx',
                    'jz 8f','mul rdx','mov rax,rdx',f'imul rdx,{den}',
                    'neg rdx',f'add rdx,{leaf(x)}','jns 8f',f'add rdx,{den}',
                    'dec rax','jmp 8f','7:','cqo',f'idiv QWORD PTR {den}','8:')
            elif y[0]=='imm':
                put('cqo','movq xmm13,r11',f'mov r11d,{y[1]}','idiv r11','movq r11,xmm13')
            else:
                put('cqo','idiv QWORD PTR '+leaf(y))
            if op=='rem':
                put('mov rax,rdx')
            return
        if op in ('add','mul','uadd','umul','xor') and len(x)==2 and len(y)>2:
            x,y=y,x
        evaluate(x,depth)
        if len(y)==2:
            source=leaf(y)
            if y[0]=='imm' and y[1]>=1<<31:
                put(f'mov edx,{y[1]}')
                source='rdx'
        else:
            if depth>=4:
                raise ValueError("expression register pressure")
            put(f'movq xmm{depth},rax')
            evaluate(y,depth+1)
            put('mov rdx,rax',f'movq rax,xmm{depth}')
            source='rdx'
        put(f'{ALU[op]} rax,{source}')
        if op in ('add','sub','mul'):
            put(f'jo {overflow}')

    matched={} if plan.memory and plan.memory.shifted else fuse(plan.sequence)
    keep={i:4+n for n,i in enumerate(matched)}
    reload={j:keep[i] for i,j in matched.items()}
    def mentions(expr,slot):
        if len(expr)==2:
            return expr==('var',slot)
        return mentions(expr[1],slot) or mentions(expr[2],slot)
    # Place a remainder directly in a dead destination, avoiding an
    # extra move through an XMM register on the loop-carried path.
    early={}
    for i,j in matched.items():
        if plan.sequence[j][0]!='set':
            continue
        dest=plan.sequence[j][1]
        if any(kind=='set' and k==dest for kind,k,_ in plan.sequence[i:j]):
            continue
        if any(mentions(expr,dest) for _,_,expr in plan.sequence[i+1:j]):
            continue
        early[i]=local_value(dest)
    committed={matched[i] for i in early}
    last_store=next(((k,0) if kind=='put' else k for kind,k,_ in reversed(plan.sequence)
                     if kind in ('put','put_at')),None)
    needed,short=paths(plan.sequence,plan.index,plan.second) if plan.second else (set(),{})
    exit_paths=[]
    def label(n):
        return f'.Lst_branch{start}_{n}'
    def terms(x):
        return x[1:] if x[0]=='all' else (x,)

    def comparison(test, scratch='rax'):
        cc,lhs,rhs = test
        a,b = leaf(lhs),leaf(rhs)
        if lhs[0]!='var' or a.startswith('['):
            put(f'mov {scratch},'+a)
            a = scratch
        if rhs[0]=='imm' and rhs[1]>=1<<31:
            put('mov edx,'+b)
            b='rdx'
        put(f'cmp {a},{b}')
        return cc

    increments = M.conditional_increments(plan.sequence) if plan.memory else {}
    skip_until=0
    put(body+':')
    if plan.second:
        put('mov [rbp+24],'+local_value(plan.last_cursor))
    for i,(kind,k,x) in enumerate(plan.sequence):
        if i < skip_until:
            continue
        if i in increments:
            slot,skip_until = increments[i]
            tests = terms(x)
            for test,reg,low in zip(tests,('rax','rdx'),('al','dl')):
                cc = comparison(test,reg)
                put('set'+cc+' '+low)
            if len(tests)>1:
                put('and al,dl')
            put('movzx eax,al',f'add {local_value(slot)},rax',f'jo {overflow}')
            e.stats['branch_sites']+=1
            e.stats['predicated_updates']+=1
            continue
        if kind=='label':
            put(label(k)+':')
            continue
        if kind=='goto':
            if i in short:
                cursor=short[i]
                cap=plan.limit if cursor==plan.index else plan.second_limit
                reg=local_value(cursor)
                if cap[0]=='imm' and cap[1]>=1<<31:
                    put('mov eax,'+leaf(cap),f'cmp {reg},rax')
                else:
                    put(f'cmp {reg},'+leaf(cap))
                put('jb '+body,f'jmp .Lst_end{start}')
            else:
                put('jmp '+label(k))
            continue
        if kind in ('exit_if','false'):
            inverse={'ne':'e','e':'ne','ge':'l','l':'ge'}
            tests = terms(x)
            after = f'.Lst_skip{start}_{i}'
            for j,test in enumerate(tests):
                cc = comparison(test)
                if kind=='exit_if' and j==len(tests)-1:
                    exit_paths.append(k)
                    put('j'+cc+' '+label(k))
                else:
                    put('j'+inverse[cc]+' '+(after if kind=='exit_if' else label(k)))
            if kind=='exit_if' and len(tests)>1:
                put(after+':')
            e.stats['branch_sites']+=1
            continue
        if plan.second and kind=='set' and k in (plan.index,plan.second):
            # A bounded cursor advances by one. No other cursor change
            # was admitted, and each entry was within a live array.
            put('inc '+local_value(k))
            if i in needed:
                put('mov [rbp+8],'+local_value(k))
            continue
        if i in committed:
            continue
        if i in reload:
            put(f'movq rax,xmm{reload[i]}')
        else:
            evaluate(x)
        if i in keep:
            if i in early:
                put(f'mov {early[i]},rdx')
            else:
                put(f'movq xmm{keep[i]},rdx')
        if kind=='put_at':
            put('mov '+M.address(arrays[k[0]],k[1])+',rax')
        elif kind=='put':
            put(f'mov [{arrays[k]}+rdi*8],rax')
        else:
            put(f'mov {local_value(k)},rax')
            if i in needed:
                put('mov [rbp+8],rax')
    if not plan.second:
        put('inc rdi')
    if plan.trim:
        put(f'lea rax,[rdi+{plan.trim}]')
        if plan.limit[0]=='imm' and plan.limit[1]>=1<<31:
            put('mov edx,'+leaf(plan.limit),'cmp rax,rdx')
        else:
            put('cmp rax,'+leaf(plan.limit))
    elif plan.limit[0]=='imm' and plan.limit[1]>=1<<31:
        put('mov eax,'+leaf(plan.limit),'cmp rdi,rax')
    else:
        put('cmp rdi,'+leaf(plan.limit))
    if plan.second:
        put(f'jae .Lst_end{start}')
        other=local_value(plan.second)
        if plan.second_limit[0]=='imm' and plan.second_limit[1]>=1<<31:
            put('mov eax,'+leaf(plan.second_limit),f'cmp {other},rax')
        else:
            put(f'cmp {other},'+leaf(plan.second_limit))
        put(f'jb {body}',f'.Lst_end{start}:')
    else:
        put(('jbe ' if plan.inclusive else 'jb ')+body,'mov [rbp+8],rdi')
    put(f'mov {frame(plan.index)},rdi')
    if last_store:
        base,delta=last_store
        put('mov rax,'+M.address(arrays[base],delta-1),'mov [rbp+40],rax')
    for slot,reg in slots.items():
        put(f'mov {frame(slot)},{reg}')
    restore()
    put(f'jmp .Lp{plan.end}',overflow+':')
    restore()
    put('jmp .Lvm80')
    for pc in exit_paths:
        put(label(pc)+':')
        restore()
        put(f'jmp .Lp{pc}')
    put(slow+':')
    for r in saved_arrays:
        put(f'movq {r},xmm{8+SAVE.index(r)}')
    e.exits.add(80)
    e.stats['stream_loops']+=1
    e.stats['divrem_pairs']+=len(matched)
