"""Ordered scalar-map loops with source-independent, guarded recognition."""
from collections import Counter
import os

import kfc_abi as K
from kun_map25 import local, operand
from kun_count271 import store


def dynamic(e, updates, loop, internal):
    if (not e.b29 or not getattr(e,"map_batch",False) or loop.guarded or
            loop.bound.inclusive or loop.other_length or loop.bound.trim or
            os.getenv("KUN_B29_MAP_BATCH")=="off"):
        return
    c=e.code
    i=loop.index
    def call(p,k):
        return c[p][0]==30 and e.gc_hints.get(c[p][1])==k
    def held(p):
        return c[p]==(34,0) and call(p+1,'gc_hold_heap')
    p=loop.body
    src=local(c,p)
    if not src or not held(p+4):
        return
    p+=6
    if local(c,p)!=i:
        return
    p+=4
    end=loop.bound
    if end.kind=='len' and end.value!=src:
        return
    bound=({'imm':'literal','var':'local','len':'length'}[end.kind],end.value)

    # Accept keys[i], keys[i*stride], and either form modulo a positive
    # literal, invariant divisor, or source length. The runtime proves
    # every original signed multiplication before strength reduction.
    stride=('literal',1)
    mode=0
    period=('literal',0)
    q,term=operand(c,p)
    if term and c[q]==(64,0):
        stride=term
        p=q+1
    if not call(p,'hcl_index'):
        p,period=operand(c,p)
        if not period:
            return
        mode=1
        if period==('local',src) and held(p) and c[p+2]==(19,0):
            period=('literal',0)
            mode=2
            p+=3
        if mode==2 or period[0]=='local':
            if c[p:p+3]!=[(34,0),(16,0),(26,0)] or c[p+3][0]!=29:
                return
            jump=c[p+3][1]
            if not p+3<jump<loop.tail:
                return
            p=jump
            internal[p]+=1
        if c[p]!=(66,0):
            return
        p+=1

    if not call(p,'hcl_index') or c[p+1][0]!=29:
        return
    success=c[p+1][1]
    if not p+1<success<loop.tail or c[success]!=(19,0) or not held(success+1):
        return
    internal[success]+=1
    key=store(c,success+3)
    if not key or key>32 or c[success+9]!=(16,1<<(key-1)):
        return
    if not call(success+10,'gc_local') or not call(success+11,'gc_reset'):
        return
    plan=updates.get(success+12)
    if not plan:
        return
    stop,op,items=plan
    receiver,item,fallback,rhs=items
    if (stop!=loop.tail or item!=('local',key) or len({src,key,i,receiver[1]})<4
            or any(x[0]=='local' and x[1] in (key,i)
                   for x in (fallback,rhs,bound,stride,period))):
        return
    # All four temporary map/key holds must be recognized in the same unit.
    if any(not held(success+12+6*k+4) for k in range(4)):
        return
    args=(receiver,('local',src),fallback,rhs,('local',i),bound,stride,period,
          ('literal',mode+4*(end.kind=='len')),('literal',op),('literal',int(os.getenv('KUN_B29_MAP_GROW')!='off')))
    return ('dynamic',i,key,args)


def rehash(e,r):
    """Validate the generated migration after the original allocator ran.

    Match calls by verified identities, not names or absolute addresses.
    Only bypass diagnostic arms if all array accesses are proven safe.
    """
    if (not e.b29 or not getattr(e,'map_batch',False) or not e.gc_hints or
        not e.kun_unit or e.flow.tape or os.getenv('KUN_B29_MAP_GROW')=='off'
        or not 110<=r.stop-r.head<=190):
        return
    c=e.code
    p=r.head
    targets=Counter()
    def need(ok):
        if not ok:
            raise ValueError()
    def ins(op,v=0):
        nonlocal p
        need(c[p]==(op,v))
        p+=1
    def load(slot):
        nonlocal p
        need(local(c,p)==slot)
        p+=4
    def call(kind):
        nonlocal p
        op,dst=c[p]
        need(op==30 and (e.gc_hints.get(dst)==kind or e.hints.get(dst)==kind))
        p+=1
    def hold():
        ins(34)
        call('gc_hold_heap')
    def field(offset):
        nonlocal p
        load(1)
        hold()
        ins(16,offset)
        op,q=c[p]
        need(op==30 and c[q:q+7]==[(18,3),(34,0),(19,0),(18,4),(17,3),(17,4),(27,0)]
             and c[q+7][0]==29 and c[q+8:q+14]==[(17,3),(21,0),(16,1),(21,0),(19,0),(31,0)])
        p+=1
        hold()
    def at(offset):
        nonlocal p
        field(offset)
        load(4)
        call('hcl_index')
        op,q=c[p]
        need(op==29 and p<q<r.stop)
        targets[q]+=1
        p=q
        ins(19)

    try:
        load(4)
        field(3)
        ins(19); ins(67); call('gc_reset'); ins(29,r.exit)
        at(3)
        ins(16,1); ins(26); call('gc_reset')
        false=c[p][1]
        ins(29,false)
        targets[false]+=1
        at(2)
        hold()
        need(store(c,p)==5)
        p+=6
        ins(16,16); call('gc_local'); call('gc_reset')
        for slot in (3,3,5):
            load(slot)
            hold()
        call('probe')
        load(5)
        hold()
        at(0)
        call('map_insert')
        ins(35); call('gc_reset')
        if c[p]==(28,p+1):
            targets[p+1]+=1
            p+=1
        need(false==p)
        load(4)
        ins(16,1); ins(62)
        need(store(c,p)==4 and p+6==r.stop)
        need(all(e.flow.incoming[j]==targets[j] for j in range(r.head+1,r.exit)))
        return r.exit,('rehash',)
    except (IndexError,ValueError):
        return


def emit(e,plan,slow):
    put=e.emit
    put('lea rsi,[rbx+r13*8]')
    if plan[0]=='rehash':
        tag=29
    else:
        tag=26
        if getattr(e,'map_index',False):
            tag=30
            e.stats['map_index_sites']+=1
            if getattr(e,'map_adapt',False):
                tag=31
                e.stats['map_adapt_sites']+=1
        _,ctr,key,args=plan
        for n,(kind,val) in enumerate(args):
            if kind=='length':
                # No unchecked dereference. Runtime substitutes source length.
                put('mov rcx,-1')
            else:
                put('mov rcx,'+(f'[rax+{val*8}]' if kind=='local' else str(val)))
            put(f'mov [rsi+{n*8}],rcx')
    put('mov rdi,rbp',f'mov edx,{tag}',f'movsxd rax,DWORD PTR [r11+{K.COLLECTION_OFFSET}]',
        'add rax,r11','sub rsp,16','mov [rsp],r11','call rax','mov r11,[rsp]','add rsp,16',
        'test eax,eax',f'jz {slow}')
    if plan[0]=='rehash':
        e.stats['rehash_loops']+=1
        return
    # Publish exactly the completed prefix, then execute any first missed
    # iteration at the original test. No stores or diagnostics are replayed.
    put('mov rax,[rbp]','lea rsi,[rbx+r13*8]','mov rdx,[rsi+88]',
        f'mov [rbp+rax*8+{8*key}],rdx',f'mov ecx,{1<<(key-1)}',
        f'or [rbp+rax*8+{K.offset(K.LOCAL_MASK)}],rcx',f'mov [rbp+{K.offset(K.HOLD)}],rcx',
        'mov rcx,[rsi+32]',f'mov [rbp+rax*8+{8*ctr}],rcx','mov [rbp+8],rcx',
        'cmp rcx,[rsi+40]',f'jne {slow}')
    e.stats['dynamic_maps']+=1
