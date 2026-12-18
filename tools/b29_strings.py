"""Closed-use byte strings. Bind HCL use sites back to verified CHV1 positions.

A statement-by-statement proof is required for every use of every packed
local. An uncertain match rejects the whole binding, including its producer.
"""
from collections import Counter, defaultdict
import hashlib
import os
from pathlib import Path
import sys

import kfc_abi as K
from kun_sroa import parse, inside, OBSERVERS
from kun_map25 import local
from kun_count271 import store

FREEZE, CONCAT, LENGTH, AT, EQUAL, PRINT = range(80,86)
LITERAL, FILL = 86,87
PACK_TAG=0x4b39395300000000
ROOT=Path(__file__).resolve().parents[1]


def setter(code,q):
    return (code[q:q+8]==[(18,5),(18,3),(34,0),(19,0),(18,4),(17,3),(17,4),(27,0)]
            and code[q+8][0]==29 and code[q+9:q+16]==[(17,3),(21,0),(16,1),(21,0),
                                                       (17,5),(20,0),(31,0)])


def printer(code,q):
    if code[q:q+9]!=[(18,10),(16,0),(18,11),(17,11),(17,10),(19,0),(27,0),
                     (29,q+17),(17,10)]:
        return False
    if code[q+9]!=(17,11) or code[q+10][0]!=30 or code[q+11:q+18]!=[
            (33,0),(17,11),(16,1),(21,0),(18,11),(28,q+3),(31,0)]:
        return False
    h=code[q+10][1]
    return (code[h:h+7]==[(18,3),(34,0),(19,0),(18,4),(17,3),(17,4),(27,0)]
        and code[h+7][0]==29 and code[h+8:h+14]==[(17,3),(21,0),(16,1),(21,0),(19,0),(31,0)])


def equal(code,q):
    return code[q:q+32]==[
        (18,21),(18,20),(17,20),(19,0),(17,21),(19,0),(26,0),(29,q+28),
        (17,20),(19,0),(18,22),(17,22),(29,q+30),(17,20),(17,22),(21,0),
        (19,0),(17,21),(17,22),(21,0),(19,0),(26,0),(29,q+28),(17,22),
        (16,1),(22,0),(18,22),(28,q+11),(16,0),(31,0),(16,1),(31,0)]


def analyze(e, decl, feed):
    """Return instruction plans. No transformation of public stack IR."""
    code=e.code
    try:
        roots,groups=parse(decl)
        if any(n.head in OBSERVERS for n in groups):
            return {}
        # An elided library frame must never suppress the original recursion
        # fault, including in a caller higher up the chain.
        fns={f.items[1].word:f for f in roots if f.head=='fn' and
             0<int(f.coord[1:].split(':')[0])<1000000}
        heights={}
        active=set()
        def height(name):
            if name in active or len(active)>=64:
                raise ValueError()
            if name not in heights:
                active.add(name)
                heights[name]=1+max((height(n.items[1].word) for n in inside(fns[name])
                    if n.head=='call' and n.items[1].word in fns),default=0)
                active.remove(name)
            return heights[name]
        if any(height(fn)>64 for fn in fns):
            return {}
        # Validate the unmodified declarations of the concatenation helper.
        allow_concat=False
        if 'string_concat' in decl:
            path=ROOT/'stdlib/hcl/string.body'
            allow_concat=(hashlib.sha256(path.read_bytes()).hexdigest()==
                '6596f0ad129fc7afde4ed2fd12b025491e988dffd4f9f9c6ab1c11dba83c1fb2'
                and path.read_text(encoding='utf8') in decl)
        positions=defaultdict(list)
        locations=[]
        pos=None
        for row in feed.splitlines():
            row=row.strip()
            if row.startswith('#@ '):
                _,line,col,fn=row.split()
                pos=(fn,'#'+line+':'+col)
            if not row or row.startswith(('#','LABEL ')):continue
            positions[pos].append(len(locations))
            locations.append(pos)
        if len(locations)+1!=len(code):return {}
        edges=Counter(b for op,b in code if op in (28,29,30))
        def helper(pc,kind):
            return code[pc][0]==30 and e.gc_hints.get(code[pc][1])==kind
        def held(pc):
            return code[pc]==(34,0) and helper(pc+1,'gc_hold_heap')
        def one(matches):
            hits=list(matches)
            if len(hits)!=1:
                raise ValueError()
            return hits[0]

        def binding(fn,b,uses):
            variable,initial=b.items[1:]
            if not variable.word:
                if variable.head!='string' or len(variable.items)!=2:return {}
                variable=variable.items[1]
            if not variable.word or variable.word.startswith('__'):return {}
            site=(fn,initial.coord)
            pcs=positions[site]
            changes={}
            if initial.word.startswith('"'):
                pc=one(i for i in pcs if helper(i,'gc_alloc'))
                start=pc-4
                n=code[start][1]
                if (not 2<=n<=4096 or code[start:pc]!=[(16,n),(16,1),(16,0),(16,0)]
                        or code[pc+1:pc+5]!=[(34,0),(16,0),(26,0),(29,pc+12)]):
                    return {}
                fill=pc+12
                after=fill+4*n
                if any(edges[k]!=int(k==fill) for k in range(start+1,after)):
                    return {}
                data=bytearray()
                for i in range(n):
                    j=fill+4*i
                    if (code[j:j+2]!=[(34,0),(16,i)] or code[j+2][0]!=16 or
                        code[j+3][0]!=30 or not setter(code,code[j+3][1]) or
                        locations[j]!=site):
                        return {}
                    data.append(code[j+2][1])
                changes[start]=(LITERAL,start+1,n)
                changes[fill]=(FILL,after,bytes(data))
            elif initial.head=='freeze':
                # Keep the length/slice check and the original error block.
                pc=one(i for i in pcs if helper(i,'gc_resize'))
                after=pc+12
                if code[pc-1]!=(17,18) or code[pc+1:pc+5]!=[(34,0),(16,0),(26,0),(29,after)]:
                    return {}
                changes[pc]=(FREEZE,after,None)
            elif allow_concat and initial.head=='call' and initial.items[1].word=='string_concat':
                pc=one(i for i in pcs if code[i][0]==30 and
                       locations[code[i][1]]==('string_concat','#3000203:1'))
                after=pc+1
                changes[pc]=(CONCAT,after,None)
            else:return {}
            slot=store(code,after+2)
            if not slot or not held(after) or not helper(after+9,'gc_local'):
                return {}
            reads=0
            for node,j,tok in uses:
                if tok is variable:continue
                # Only direct immutable operations consume this binding.
                key=(fn,tok.coord)
                reads+=1
                at=one(k for k in positions[key] if local(code,k)==slot and held(k+4))
                if node.head=='len' and j==1:
                    end=at+6
                    if code[end]!=(19,0) or locations[end]!=key:return {}
                    changes[end]=(LENGTH,end+1,None)
                elif node.head=='print' and j==1:
                    end=at+6
                    if code[end][0]!=30 or not printer(code,code[end][1]):return {}
                    changes[end]=(PRINT,end+1,None)
                elif node.head=='=' and j in (1,2):
                    pc=one(k for k in positions[(fn,node.coord)] if code[k][0]==30 and
                           e.hints.get(code[k][1])=='equal' and equal(code,code[k][1]))
                    if pc<=at:return {}
                    changes[pc]=(EQUAL,pc+1,None)
                elif node.head=='at' and j==1:
                    pc=one(k for k in positions[(fn,node.coord)] if helper(k,'hcl_index'))
                    op,ok=code[pc+1]
                    if pc<=at or op!=29 or ok<=pc+2 or code[ok]!=(19,0) or edges[ok]!=1:
                        return {}
                    changes[pc]=(AT,ok+1,None)
                else:
                    # Aliases, reassignment, FFI, return and all other calls.
                    return {}
            return changes if reads else {}

        result={}
        for fn,f in fns.items():
            uses=defaultdict(list)
            for n in inside(f):
                for j,t in enumerate(n.items):
                    if t.word:uses[t.word].append((n,j,t))
            for b in inside(f):
                if b.head!='let' or len(b.items)!=3:continue
                dst=b.items[1]
                sym=dst.word or (dst.items[1].word if len(dst.items)==2 else '')
                try: plans=binding(fn,b,uses[sym])
                except (ValueError,IndexError):continue
                if any(p in result and result[p]!=row for p,row in plans.items()):
                    return {}
                result.update(plans)
        if os.getenv('KUN_B29_EXPLAIN')=='1' and result:
            print('B-29 packed strings',dict((pc,x[0]) for pc,x in result.items()),file=sys.stderr)
        return result
    except (ValueError,KeyError,IndexError,RecursionError,OSError):
        return {}


def prepare(e,plans):
    """Never let another whole-loop shortcut bypass an indexed operation."""
    if e.flow.tape:
        e.packed_strings={}
        return
    for start,(_,end,_) in e.packed_strings.items():
        e.starts.update((start,end))
        for head,plan in list(plans.items()):
            if head<=start<plan.region.exit:
                del plans[head]
                e.guarded_entries.discard(head)
    e.stats['ir_plans']=len(plans)
    e.stats['equiv_loops']=sum(bool(p.ir and p.ir.proof!='direct') for p in plans.values())


def emit(e,pc,plan):
    op,end,data=plan
    put=e.emit
    if op==LITERAL:
        # Change only the requested physical cell count; use the existing
        # gc_alloc entry, including all slow paths and stack protections.
        put('cmp r13,65536','jae .Lvm46',f'mov QWORD PTR [rbx+r13*8],{(data+7)//8}',
            'inc r13',f'jmp .Lp{end}')
        return
    if op==FILL:
        put('mov rax,[rbx+r13*8-8]',f'mov rdx,{PACK_TAG|len(data)}','mov [rbp+rax*8-24],rdx')
        for off in range(0,len(data),8):
            word=int.from_bytes(data[off:off+8],'little')
            put(f'mov rdx,{word}',f'mov [rbp+rax*8+{8+off}],rdx')
        put(f'jmp .Lp{end}')
        e.stats['packed_strings']+=1
        e.stats['packed_bytes']+=len(data)
        return
    argc=2 if op in (FREEZE, CONCAT, AT, EQUAL) else 1
    outputs=int(op!=PRINT)
    slow=f'.Lstr_public{pc}'
    put(f'cmp r13,{argc}','jb .Lvm46')
    if op in (FREEZE,CONCAT):
        put('cmp r13,65400',f'ja {slow}','cmp DWORD PTR [r14],65500',f'ja {slow}')
    put('mov rdi,rbp',f'lea rsi,[rbx+r13*8-{8*argc}]',f'mov edx,{op}',
        f'movsxd rax,DWORD PTR [r11+{K.COLLECTION_OFFSET}]','add rax,r11',
        'sub rsp,16','mov [rsp],r11','call rax','mov r11,[rsp]','add rsp,16',
        'test eax,eax',f'jz {slow}')
    if op==PRINT:put('cmp eax,3','je .Lvm46')
    if argc!=outputs:put(f'sub r13,{argc-outputs}')
    if op==AT:
        put('cmp eax,2',f'je .Lp{pc+2}')
    put(f'jmp .Lp{end}',slow+':')
    e.stats['packed_strings' if op in (FREEZE,CONCAT) else 'packed_reads']+=1
