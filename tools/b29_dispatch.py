"""Dense discriminant dispatch and checked scalar leaf calls.

Recognize actual verified CHV1 shapes. An ordinary match without this exact
shape is never treated as a virtual call. All side-effecting arms stay in
the original code. Failed speculative leaf reads/arithmetic resume before
the wrapper, with its operands and guest frames unchanged.
"""
import re,os
import kfc_abi as K
import kun_opt as opt
import b29_records as rec

HOLD=['DUP','CALL gc_hold_heap']
def local(i):return ['LOAD 0',f'LIT {i}','ADD','GET']
def store(i):return ['STORE 1','LOAD 0',f'LIT {i}','ADD','LOAD 1','PUT']
def mark(i):return [f'LIT {1<<(i-1)}','CALL gc_local']

class Decline(Exception):pass
def need(v):
    if not v:raise Decline

def wrapper(blocks,h):
    head,err,entry=blocks[h:h+3]
    need(len(head.labels)==1 and head.last_op()=='JZ' and
         tuple(x.asm() for x in head.code[:-1])==opt._GUARD and
         err.last_op()=='JMP' and err.code[-1].arg=='hcl_msg311' and
         entry.labels==[head.code[-1].arg])
    # Validate every reachable operation on the success path. Branch
    # destinations are resolved by label, not by a guessed arm length.
    block=entry
    code=[x.asm() for x in block.code]
    pos=0
    def take(items):
        nonlocal pos
        need(code[pos:pos+len(items)]==list(items))
        pos+=len(items)
    take(opt._ENTER_FRAME)
    arity=opt.slot_write(block.code,pos)
    need(1<=arity<=10)
    for slot in range(arity,0,-1):
        take(store(slot))
        if slot==1:take(mark(1))
    enum=arity+1
    take(local(1)+HOLD+store(enum)+mark(enum)+['CALL gc_reset'])
    take(local(enum)+HOLD+['LIT 0','CALL arr_get','DROP','CALL gc_reset'])
    tags=local(enum)+HOLD+['LIT 0','CALL arr_get']
    arms=[]
    while len(arms)<24:
        t=len(arms)
        if code[pos:pos+len(tags)]==tags:
            take(tags+[f'LIT {t}','EQ','CALL gc_reset'])
            need(len(code)==pos+1 and block.last_op()=='JZ')
            nxt=block.code[-1].arg
            h+=1
            yes=blocks[h+2]
            need(not yes.labels)
            code=[x.asm() for x in yes.code]
            pos=0
        else:nxt=None
        dst=enum+t+1
        take(local(enum)+HOLD+[f'LIT {t+1}','CALL arr_get']+HOLD+store(dst)+mark(dst)+['CALL gc_reset'])
        take(local(dst)+HOLD)
        for i in range(2,arity+1):take(local(i))
        need(re.fullmatch(r'CALL f[0-9]+',code[pos]))
        arms.append(code[pos][5:]);pos+=1
        take(opt._LEAVE)
        need(pos==len(code))
        if nxt is None:return arity,arms
        # No other entry in this function can change the meaning of a JZ.
        while h+3<len(blocks):
            h+=1;block=blocks[h+2]
            if nxt in block.labels:break
            need(not any(re.fullmatch(r'f[0-9]+',s) for s in block.labels))
        need(block.labels==[nxt])
        code=[x.asm() for x in block.code];pos=0
    raise Decline

def leaf(unit,nargs):
    need(unit.count==nargs and unit.refs=={0} and len(unit.code)<=104)
    stack=[]
    slots={s:('arg',s-1) for s in range(1,nargs+1)}
    actions=[]
    code=unit.code
    pos=0
    while pos<len(code):
        x=code[pos]
        at=opt.slot_read(code,pos)
        dest=opt.slot_write(code,pos)
        if at:
            need(at in slots)
            stack.append(slots[at]);pos+=4
        elif dest:
            need(stack and dest>nargs and dest not in slots)
            actions.append(stack.pop());slots[dest]=('temp',len(actions)-1)
            pos+=6
        elif x.op=='LIT':
            stack.append(('lit',x.arg));pos+=1
        elif x.asm()=='CALL gc_reset':
            pos+=1
        elif [z.asm() for z in code[pos:pos+2]]==HOLD:
            need(stack and stack[-1]==('arg',0));pos+=2
        elif x.asm()=='CALL arr_get':
            idx=stack.pop()
            need(idx[0]=='lit' and idx[1]<63 and stack.pop()==('arg',0))
            stack.append(('field',idx[1]));pos+=1
        elif x.op in rec.ARITH:
            b=stack.pop();a=stack.pop()
            stack.append((x.op,a,b));pos+=1
        else:raise Decline
    need(len(stack)==1 and len(actions)<=12)
    return actions+[stack[0]]

def switch(e,start,stop,get):
    """Validate the optimized tag test chain. Jump only to the original
    payload-load PCs. No initializer, method, or allocation is skipped."""
    code=e.code
    def access(p,slot,index):
        return (code[p:p+5]==[(17,0),(16,slot),(21,0),(19,0),(34,0)]
                and code[p+5][0]==30 and e.gc_hints.get(code[p+5][1])=='gc_hold_heap'
                and code[p+6:p+8]==[(16,index),(30,get)])
    for p in range(start,min(start+180,stop-12)):
        if code[p]!=(17,0) or code[p+1][0]!=16:continue
        slot=code[p+1][1]
        if not 1<=slot<=63 or not access(p,slot,0):continue
        q=p;arms=[]
        for t in range(24):
            if q+12>=stop:break
            if not access(q,slot,0):
                if len(arms)>=2 and access(q,slot,t+1):
                    return p,slot,arms+[q]
                break
            if not (code[q+8:q+10]==[(16,t),(26,0)] and code[q+10][0]==30 and
                    e.gc_hints.get(code[q+10][1])=='gc_reset' and code[q+11][0]==29
                    and access(q+12,slot,t+1)):break
            target=code[q+11][1]
            if target<=q+12 or target>=stop:break
            arms.append(q+12);q=target
    return None

def prepare(e,raw):
    e.dynamic16={};e.tag_switches={};e.used16=set()
    if (not raw or not e.b29 or not e.gc_hints or e.linked_kun or e.flow.tape
        or os.getenv('KUN_B29_DISPATCH')=='off' or not re.search(r'(?m)^#@ \d+ \d+ (kzd|kzinvoke)\d+$',raw)):
        return
    blocks=opt.parse(raw)
    units=rec.bodies(raw)
    if getattr(e,"ic_mode","off")=="auto":
        import b29_tier
        units=b29_tier.checked_units(raw,units)
    pos={};pc=0
    for b in e.graph.blocks:
        for tag in b.labels:pos[tag]=pc
        pc+=len(b.code)
    if pc+1!=len(e.code) or 'arr_get' not in pos:return
    graph=opt.Graph(blocks)
    if not opt.known_access_helpers(blocks,graph):return
    get=pos['arr_get']
    # Validate the actual helper target, including its checked jump.
    if not (e.code[get:get+7]==[(18,3),(34,0),(19,0),(18,4),(17,3),(17,4),(27,0)]
            and e.code[get+7][0]==29 and e.code[get+8:get+14]==[(17,3),(21,0),(16,1),(21,0),(19,0),(31,0)]):return
    starts=sorted(at for name,at in pos.items() if re.fullmatch(r'f[0-9]+',name))
    budget=512
    for h,b in enumerate(blocks[:-2]):
        if not b.code or len(b.labels)!=1 or b.labels[0] not in pos:continue
        if not re.fullmatch(r'(?:kzd|kzinvoke)[0-9]+',b.code[0].pos.name):continue
        begin=pos[b.labels[0]]
        end=next((x for x in starts if x>begin),pc)
        candidate=switch(e,begin,end,get)
        if candidate:
            at,slot,arms=candidate
            e.tag_switches[at]=(slot,arms)
            e.starts.update([at]+arms)
        try:
            n,methods=wrapper(blocks,h)
            if len(methods)>budget:continue
            plans=[]
            for name in methods:
                try:plan=leaf(units[name],n)
                except (KeyError,IndexError,Decline):plan=None
                if getattr(e,'ic_mode','off')=='auto' and name in units and units[name].count==n:
                    import b29_tier
                    if not b29_tier.postfix(plan):
                        try:ir=b29_tier.linear(units[name],True)
                        except (KeyError,IndexError,ValueError):ir=[]
                        if ir:plan={'ir':ir,'baseline':plan}
                plans.append(plan)
            if any(plans):
                e.dynamic16[begin]=(n,plans)
                budget-=len(methods)
        except (Decline,ValueError,KeyError,IndexError,RecursionError):pass
    if os.environ.get('KUN_B29_EXPLAIN')=='1' and (e.dynamic16 or e.tag_switches):
        import sys
        print('B-29 dispatch:',len(e.dynamic16),'guarded wrappers,',len(e.tag_switches),'jump tables',file=sys.stderr)

def guard(put,slow):
    put('cmp r13,65472',f'ja {slow}','cmp DWORD PTR [r14],65520',f'ja {slow}',
        f'cmp QWORD PTR [rbp],{K.FIRST_FRAME}',f'jb {slow}',
        f'cmp QWORD PTR [rbp],{K.CALL_LIMIT-384}',f'jae {slow}',
        f'cmp QWORD PTR [rbp+{K.ROOTS*8}],{K.ROOT_LIMIT-128}',f'ja {slow}')

def record(put,slow):
    put(f'cmp rax,{K.FIRST_BLOCK+5}',f'jb {slow}',f'cmp rax,[rbp+{8*K.FRONTIER}]',f'jae {slow}',
        f'cmp rax,{K.HEAP_END}',f'jae {slow}',f'lea rdx,[rax-{K.EMPTY_STRING}]',
        f'bt QWORD PTR [rbp+{8*K.BITMAP}],rdx',f'jnc {slow}',
        'cmp QWORD PTR [rbp+rax*8-32],3',f'jne {slow}',
        'mov rdx,[rbp+rax*8]','cmp rdx,63',f'ja {slow}',
        'lea rcx,[rdx+rax]',f'cmp rcx,[rbp+{8*K.FRONTIER}]',f'jae {slow}',
        f'cmp rcx,{K.HEAP_END}',f'jae {slow}')

def branch(put,prefix,labels,slow):
    put('cmp rdx,'+str(len(labels)+1),f'jne {slow}','mov rcx,[rbp+rax*8+8]',
        f'cmp rcx,{len(labels)}',f'jae {slow}')
    if len(labels)==1:
        put('jmp '+labels[0]);return
    table=prefix+'_cases'
    put(f'lea rsi,[rip+{table}]','movsxd rdx,DWORD PTR [rsi+rcx*4]','add rdx,rsi','jmp rdx',
        '.balign 4',table+':')
    for label in labels:put(f'.long {label}-{table}')

def emit_switch(e,at):
    slot,arms=e.tag_switches[at]
    slow=f'.Lrepeat_tag{at}';put=e.emit
    guard(put,slow)
    put('mov rcx,[rbp]',f'mov rax,[rbp+rcx*8+{slot*8}]',
        f'mov rdx,[rbp+rcx*8+{K.SHADOW*8}]',f'cmp rdx,[rbp+{K.ROOTS*8}]',f'jne {slow}')
    record(put,slow)
    labels=[f'.Lp{i}' for i in arms]
    if getattr(e,'ic_mode','off')!='off':
        import b29_tier
        b29_tier.new_site(e,at)
        b29_tier.branch(e,f'.Lmatch{at}',labels,slow)
    else:branch(put,f'.Lmatch{at}',labels,slow)
    put(slow+':')
    e.stats['dispatch_tables']+=1

def emit_call(e,pc,target):
    n,plans=e.dynamic16[target]
    e.used16.add(target)
    if getattr(e,'ic_mode','off')!='off':
        import b29_tier
        b29_tier.new_site(e,pc)
    slow=f'.Ldynslow{pc}'
    e.emit(f'cmp r13,{n}',f'jb {slow}',f'lea rdi,[rip+{slow}]',f'lea r10,[rip+.Lp{pc+1}]',
           f'jmp .Ldyn{target}',slow+':')
    e.stats['dispatch_sites']+=1

def finish(e):
    put=e.emit
    for t in sorted(e.used16):
        n,plans=e.dynamic16[t]
        prefix=f'.Ldyn{t}'; slow=prefix+'_reject'
        put(prefix+':','mov r9,rsp')
        guard(put,slow)
        put(f'mov rax,[rbx+r13*8-{8*n}]')
        if getattr(e,'ic_mode','off')=='auto':
            import b29_tier
            b29_tier.memo(e,prefix,n,min(len(plans),4))
        record(put,slow)
        baseline=[p.get('baseline') if isinstance(p,dict) else p for p in plans]
        arms=[prefix+'_'+str(i) if p else slow for i,p in enumerate(baseline)]
        if getattr(e,'ic_mode','off')!='off':
            import b29_tier
            b29_tier.branch(e,prefix,arms,slow,n,plans)
        else:branch(put,prefix,arms,slow)
        for i,seq in enumerate(baseline):
            if not seq:continue
            e.stats['dispatch_arms']+=1
            put(arms[i]+':',f'mov rax,[rbp+rax*8+{(2+i)*8}]')
            record(put,slow)
            put('mov r8,rax','mov rsi,rdx')
            def expr(node):
                k,a=node[:2]
                if k=='lit':put(f'mov eax,{a}')
                elif k=='arg':
                    put(f'mov rax,[rbx+r13*8-{8*(n-a)}]' if a else 'mov rax,r8')
                elif k=='field':
                    put(f'cmp rsi,{a}',f'jbe {slow}',f'mov rax,[rbp+r8*8+{8*(a+1)}]')
                elif k=='temp':put(f'mov rax,[r9-{8*(a+1)}]')
                else:
                    expr(a)
                    put('push rax')
                    expr(node[2])
                    put('mov rcx,rax','pop rax',rec.ARITH[k]+' rax,rcx')
                    if k.startswith('I'):put('jo '+slow)
            for j,term in enumerate(seq):
                expr(term)
                if j+1<len(seq):put('push rax')
            put('mov rsp,r9',f'mov [rbx+r13*8-{8*n}],rax')
            if n>1:put(f'sub r13,{n-1}')
            put('jmp r10')
        put(slow+':','mov rsp,r9','jmp rdi')
