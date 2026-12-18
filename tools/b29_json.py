"""Use/escape proof for private JSON values after the real Kun type check.

An eligibility decision is per producer, never per function name. Both the
source position and the final call target must match for every consumer.
"""
from collections import defaultdict
import os
import re
import sys
from kun_sroa import parse, inside, OBSERVERS

OPS = {"json_parse":46, "json_get":47, "json_int":48, "json_at":49, "json_size":50}


def placements(emitter, feed):
    pc=0
    pos=None
    sites=defaultdict(list)
    for row in feed.splitlines():
        row=row.strip()
        if row.startswith("#@ "):
            _,line,col,fn=row.split()
            pos=(fn, f"#{line}:{col}")
        if not row or row.startswith(("#","LABEL ")):
            continue
        if row.startswith("CALL ") and pos and emitter.code[pc][0]==30:
            kind=emitter.hints.get(emitter.code[pc][1])
            if kind in OPS:
                sites[pos+(kind,)].append(pc)
        pc+=1
    if pc+1!=len(emitter.code):
        raise ValueError("source map does not match the image")
    return sites


def scope(fn, sites):
    nodes=list(inside(fn))
    parent={id(x):n for n in nodes for x in n.items if x.items}
    uses=defaultdict(list)
    for n in nodes:
        for j,t in enumerate(n.items):
            if t.word:
                uses[t.word].append((n,j))
    name=fn.items[1].word

    def match(call):
        # A generated match has one immediate discriminant test, followed
        # by extraction of an immutable scalar or document arm. The temporary
        # result itself must not be copied, stored, returned, or re-read.
        decl=parent.get(id(call))
        if not decl or decl.head!="let" or len(decl.items)!=3 or decl.items[2] is not call:
            return
        sym=decl.items[1].word
        if not re.fullmatch(r"__gm[0-9]+",sym):
            return
        block=parent.get(id(decl))
        if not block or block.head!="do" or len(block.items)!=4 or block.items[1] is not decl:
            return
        drop,branch=block.items[2:]
        if drop.head!="drop" or branch.head!="if" or len(branch.items)!=4:
            return
        fields=defaultdict(list)
        for node,j in uses[sym]:
            if node is decl and j==1:
                continue
            if j!=1 or node.head!="field" or len(node.items)!=3:
                return
            fields[node.items[2].word].append(node)
        if set(fields)-{"__gres","__gv0","__gv1"} or len(fields["__gres"])!=2:
            return
        if len(fields["__gv0"])!=1 or len(fields["__gv1"])>1:
            return
        # Ensure every read occurs before the corresponding arm runs.
        for tag in ("__gv0","__gv1"):
            for field in fields[tag]:
                init=parent[id(field)]
                arm=parent[id(init)]
                if (init.head!="let" or len(init.items)!=3 or arm.head!="do"
                        or not any(arm is x for x in branch.items[2:]) or arm.items[1] is not init):
                    return
        return parent[id(fields["__gv0"][0])]

    def pc(call):
        hits=sites.get((name,call.coord,call.items[1].word),())
        if len(hits)!=1:
            raise ValueError("missing or ambiguous native call")
        return hits[0]

    return nodes, parent, uses, match, pc


def flow(fn,producer,scopes,callers):
    """Resolve all owners of a value in a closed translation unit.

    A document is allowed to outlive a function only if *all* callers and
    consumers have been followed. The compact record is a real KFC object,
    not a borrowed stack pointer. No list, record or unknown call is trusted.
    """
    nodes,parent,uses,match,pc=scopes[fn]
    binding=match(producer)
    if not binding or not re.fullmatch(r"__gb[0-9]+",binding.items[1].word):
        return
    plan={pc(producer):46}
    work=[(fn,binding)]
    visited=set()
    while work:
        owner,decl=work.pop()
        if id(decl) in visited:
            continue
        if len(visited)>=64 or decl.head not in ("let","json_doc"):
            return
        visited.add(id(decl))
        local=decl.items[1].word
        if not local:
            return
        nodes,parent,uses,match,pc=scopes[owner]
        for node,j in uses[local]:
            if node is decl and j==1:
                continue
            if node.head=="let" and j==2 and len(node.items)==3:
                work.append((owner,node))
                continue
            if node.head=="return" and j==1:
                if not callers[owner]:
                    return
                for caller,site in callers[owner]:
                    init=scopes[caller][1].get(id(site))
                    if not init or init.head!="let" or len(init.items)!=3 or init.items[2] is not site:
                        return
                    work.append((caller,init))
                continue
            if node.head!="call" or j<2:
                return
            kind=node.items[1].word
            if kind in scopes:
                param=scopes[kind][0][0].items[2].items[j-2]
                if param.head!="json_doc":
                    return
                work.append((kind,param))
                continue
            if kind not in OPS or kind=="json_parse" or j!=2:
                return
            if kind=="json_int" and not match(node):
                return
            plan[pc(node)]=OPS[kind]
    return plan if len(plan)>1 else None



def arena_tag(emitter, fn, producer, scopes, plan):
    """A temporary arena is private to a single loop match in this frame.

    Require direct users, inside the success arm, only. The caller has
    already established a closed acyclic call graph, verified native sites
    and the exact parse-result and integer-result discriminant protocol.
    A second visit to this PC must therefore be past the end of the arm.
    """
    from kun_count271 import store
    _, parent, uses, match, pc = scopes[fn]
    decl = match(producer)
    arm = parent[id(decl)]
    loop = arm
    while loop is not None and loop.head != "while":
        loop = parent.get(id(loop))
    if loop is None:
        return
    for consumer, j in uses[decl.items[1].word]:
        if consumer is decl and j == 1:
            continue
        if (consumer.head != "call" or j != 2 or
                not arm.start < consumer.start < consumer.end <= arm.end):
            return
        kind = consumer.items[1].word
        if kind not in OPS or kind == "json_parse" or plan.get(pc(consumer)) != OPS[kind]:
            return

    # Locate the live, precise KFC root that will receive this result.
    # gc_enter clears the local bitmap, so a slot is never borrowed from
    # an older activation or another function at the same frame address.
    start = pc(producer)
    c = emitter.code
    def call(at,name):
        return c[at][0]==30 and emitter.gc_hints.get(c[at][1])==name
    slot = store(c,start+3)
    if (not slot or slot > 32 or start >= 1<<18 or c[start+1] != (34,0)
            or not call(start+2,"gc_hold_heap") or c[start+9] != (16,1<<(slot-1))
            or not call(start+10,"gc_local") or not call(start+11,"gc_reset")):
        return
    return 54 | (slot<<8) | (start<<14)

def analyze(emitter,decl,feed):
    try:
        roots,groups=parse(decl)
        if any(n.head in OBSERVERS for n in groups):
            return {}
        sites=placements(emitter,feed)
        merged={}
        scopes={}
        callers=defaultdict(list)
        for f in roots:
            if f.head=="fn" and 0<int(f.coord[1:].split(":")[0])<1000000:
                name=f.items[1].word
                if name in scopes:
                    return {}
                scopes[name]=scope(f,sites)
        candidates=[]
        for f in roots:
            if f.head!="fn":
                continue
            fn=f.items[1].word
            for node in inside(f):
                if node.head!="call":
                    continue
                target=node.items[1].word
                if target in scopes:
                    if fn not in scopes:
                        return {}
                    callers[target].append((fn,node))
                elif target=="json_parse" and fn in scopes:
                    candidates.append((fn,node))
        # Compact helpers bypass ordinary HCL frames. Require a closed,
        # shallow, acyclic user call graph, including callers that do not
        # receive the document. Near the recursion limit the original
        # helper stack checks (and their function names) are observable.
        depth={}
        active=set()
        def height(name):
            if name in depth:
                return depth[name]
            if name in active or len(active)>=64:
                raise ValueError("recursive or deep call chain")
            active.add(name)
            level=1+max((height(caller) for caller,_ in callers[name]),default=0)
            active.remove(name)
            depth[name]=level
            return level
        if any(height(name)>64 for name in scopes):
            return {}
        arenas={}
        for fn,producer in candidates:
            try:
                plan=flow(fn,producer,scopes,callers)
                if plan:
                    merged.update(plan)
                    if getattr(emitter,"json_arena",False):
                        tag=arena_tag(emitter,fn,producer,scopes,plan)
                        if tag is not None:
                            arenas[tag>>14]=tag
            except (ValueError,KeyError,IndexError):
                continue
        if os.getenv("KUN_B29_EXPLAIN")=="1":
            print("B-29 compact JSON",dict(sorted(merged.items())),file=sys.stderr)
            if arenas:
                print("B-29 JSON arenas", {pc:(tag>>8)&63 for pc,tag in arenas.items()},file=sys.stderr)
        emitter.json_arenas=arenas
        return merged
    except (ValueError,IndexError,KeyError,RecursionError):
        return {}

def constant_keys(emitter):
    """Prove the contiguous constant-string constructor on a JSON lookup.

    Only a successful packed read skips its private string allocation. Keep
    the entire literal, its error branch and the normal call as fallback.
    """
    c=emitter.code
    edges=emitter.flow.incoming
    def helper(pc, name):
        return c[pc][0]==30 and emitter.gc_hints.get(c[pc][1])==name
    def setter(k):
        return (c[k:k+8]==[(18,5),(18,3),(34,0),(19,0),(18,4),(17,3),(17,4),(27,0)]
                and c[k+8][0]==29 and c[k+9:k+16]==[(17,3),(21,0),(16,1),(21,0),
                                                      (17,5),(20,0),(31,0)])
    out={}
    for end,tag in emitter.compact.items():
        if tag!=47 or end<22 or c[end-2]!=(34,0) or not helper(end-1,'gc_hold_heap'):
            continue
        p=end-2
        data=[]
        while p>=4 and len(data)<16:
            if c[p-4]!=(34,0) or c[p-3][0]!=16 or c[p-2][0]!=16 or c[p-1][0]!=30:
                break
            if not setter(c[p-1][1]) or c[p-2][1]>255:
                break
            p-=4
            data.append((c[p+1][1],c[p+2][1]))
        data.reverse()
        if not data or any(j!=k for j,(k,_) in enumerate(data)):
            continue
        # The jump must bypass exactly the generated source-error block.
        start=p-16
        if start<0 or c[start:start+4]!=[(16,len(data)),(16,1),(16,0),(16,0)]:
            continue
        if not helper(start+4,'gc_alloc') or c[start+5:start+9]!=[(34,0),(16,0),(26,0),(29,p)]:
            continue
        if any(edges[k]!=int(k==p) for k in range(start+1,end+1)):
            continue
        out[start]=(end+1,bytes(v for _,v in data))
        emitter.starts.update((start,end+1))
    return out


def emit_key(e,start,plan):
    import kfc_abi as K
    end,data=plan
    slow=f'.Lkey_original{start}'
    # The caller has already evaluated the document and parent operands.
    # Pack the literal in unused stack cells, keeping operand depth unchanged
    # until the runtime confirms it recognized the private document.
    e.emit('cmp r13,2',f'jb {slow}','cmp r13,65460',f'ja {slow}',
           'cmp DWORD PTR [r14],65504',f'ja {slow}',
           f'cmp QWORD PTR [rbp+{K.offset(K.ROOTS)}],{K.ROOT_LIMIT}',f'jae {slow}',
           'lea rsi,[rbx+r13*8-16]',f'mov QWORD PTR [rsi+16],{len(data)}')
    for off in (0,8):
        word=int.from_bytes(data[off:off+8],'little')
        e.emit(f'mov rax,{word}', f'mov [rsi+{24+off}],rax')
    # A literal get can be consumed immediately by the proven integer
    # match. The older stack operand is the integer caller's document.
    # Require identity at runtime: json.int(a,json.get(b,...)) is legal.
    fused=getattr(e,'json_quick',False) and e.compact.get(end)==48
    if fused:
        e.starts.add(end+1)
        e.emit('cmp r13,3',f'jb {slow}', 'mov rax,[rsi-8]', 'cmp rax,[rsi]',f'jne {slow}')
        e.stats['json_fused_reads']+=1
    e.emit('mov rdi,rbp',f'mov edx,{95 if fused else 51}',f'movsxd rax,DWORD PTR [r11+{K.JSON_OFFSET}]',
           'add rax,r11','sub rsp,16','mov [rsp],r11','call rax','mov r11,[rsp]',
           'add rsp,16','test eax,eax',f'jz {slow}',
           *(['cmp eax,2','jne 7f','dec r13',f'jmp .Lp{end}','7:'] if fused else []),
           'sub r13,2' if fused else 'dec r13',
           f'jmp .Lp{end+int(fused)}',slow+':')
    e.stats['compact_literals']+=1
