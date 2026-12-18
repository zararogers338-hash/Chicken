"""Recognize integer array helpers from checked, relocated CHV1.

Only a complete, acyclic body with an exact frame/argument layout can be
used. The caller still emits every original instruction as a fallback.
"""
from dataclasses import dataclass
import kfc_abi as K
from b29_nest_decode import Decoder,Reject,DIV_ERROR
from b29_nest_ir import exprs,terms,walk
from kun_count271 import store

@dataclass(frozen=True)
class Leaf:
    arity: int
    refs: frozenset
    tree: tuple
    result: int
    depth: int
    modifies: bool
    nested_loop: bool


def layout(d):
    c=d.code
    h=d.head
    if c[h:h+10]!=[(17,0),(18,1),(17,0),(16,K.FRAME_CELLS),(21,0),(34,0),
                   (16,K.FRAME_LIMIT),(27,0),(16,0),(26,0)]:
        d.reject('not an ordinary frame')
    d.skip_cold(h+10,DIV_ERROR,d.end)
    p=d.pc
    if c[p:p+9]!=[(18,0),(17,0),(17,1),(20,0),(17,0),(16,64),(21,0),(16,0),(20,0)]:
        d.reject('non-numeric frame')
    p+=9
    if not d.call(p,'gc_enter'):d.reject('unknown frame initialization')
    p+=1
    n=store(c,p)
    if not n or n>16:d.reject('unsupported arity')
    refs=set()
    for slot in range(n,0,-1):
        if store(c,p)!=slot:d.reject('argument order')
        p+=6
        if d.call(p+1,'gc_local'):
            if c[p]!=(16,1<<(slot-1)):d.reject('unknown reference mask')
            p+=2
            refs.add(slot)
    d.pc=p
    return n,frozenset(refs)


def canonical(d,body,dest):
    # A direct early return is represented by an if/else. Do not duplicate
    # or move later memory effects across the test.
    result=[]
    for i,s in enumerate(body):
        if s[0]=='yield':
            if i!=len(body)-1:d.reject('instructions after return')
            return tuple(result+[('set',dest,s[1])])
        if s[0]=='if' and s[2] and s[2][-1][0]=='yield' and not s[3]:
            yes=canonical(d,s[2],dest)
            no=canonical(d,body[i+1:],dest)
            return tuple(result+[('if',s[1],yes,no)])
        result.append(s)
    d.reject('no unconditional result')


def validate(d,body,assigned,refs):
    assigned=assigned.copy()
    for s in body:
        if s[0]=='reject':continue
        if s[0] not in ('set','store','if','loop'):d.reject('nonlocal transfer')
        for term in terms(s):
            for x in exprs(term):
                op,k=x[:2]
                if op=='var' and k not in assigned:d.reject('uninitialized scalar or handle')
                if op in ('len','at') and k not in refs:d.reject('non-parameter array')
        if s[0]=='loop':
            if refs:d.reject('array helper with a loop')
            validate(d,s[2],assigned,refs)
        elif s[0]=='if':
            assigned=validate(d,s[2],assigned,refs)&validate(d,s[3],assigned,refs)
        elif s[0]=='set':
            if s[1] in refs:d.reject('replaced handle')
            assigned.add(s[1])
        elif s[1] not in refs:d.reject('non-parameter store')
    return assigned


def identify(e,pc):
    d=Decoder(e,pc)
    d.end=min(d.end,pc+1100)
    d.leaf=True
    n,refs=layout(d)
    d.loopable=not refs
    seq=[]
    while d.pc<d.end:
        if d.call(d.pc,'gc_reset'):
            d.pc+=1
            continue
        s=d.statement(d.end,1)
        if s[0]=='batch':seq.extend(s[1])
        else:seq.append(s)
        if seq[-1][0]=='yield':break
        if len(seq)>120:d.reject('accessor size')
    if d.pc>d.end:d.reject('instruction limit')
    for k in range(pc+1,d.pc):
        if e.flow.incoming[k]!=d.edges[k]:d.reject('external entry')
    dest=d.fresh()
    body=canonical(d,seq,dest)
    defined=validate(d,body,set(range(1,n+1))-refs,refs)
    if dest not in defined:d.reject('missing result')
    tree=('block',('lit',1),body)
    ns=list(walk(tree))
    if len(ns)>150 or sum(1 for s in ns for x in terms(s) for _ in exprs(x))>900:
        d.reject('expanded accessor size')
    return Leaf(n,refs,tree,dest,d.call_depth,any(s[0]=='store' for s in ns),
                any(s[0]=='loop' for s in ns))


def discover(e,positions):
    e.nest_leaves={}
    e.nest_calls={}
    reserved=set(e.gc_hints)|set(getattr(e,'builtins14',{}))|set(getattr(e,'hints',{}))
    todo=sorted({x for op,x in e.code if op==30 and x not in reserved and 0<=x<len(positions)
                 and 0<positions[x].row<2000000 and e.code[x]==(17,0)})
    # Resolve already verified callees first. Recursive SCCs never enter the set.
    for _ in range(4):
        count=len(e.nest_leaves)
        for target in todo[:256]:
            if target in e.nest_leaves:continue
            try:
                leaf=identify(e,target)
                if leaf.depth<=3:e.nest_leaves[target]=leaf
            except (Reject,IndexError,RecursionError):
                pass
        if len(e.nest_leaves)==count:break


def expand(d,fn,args,prefix):
    mapping={}
    for i,arg in enumerate(args,1):
        if i in fn.refs:
            if arg[0]!='ref':d.reject('expected rooted array argument')
            mapping[i]=arg[1]
        else:
            if arg[0]=='ref':d.reject('unexpected array argument')
            tmp=d.fresh()
            prefix.append(('set',tmp,arg))
            mapping[i]=tmp

    def remap(k):
        if k not in mapping:mapping[k]=d.fresh()
        return mapping[k]

    def rewrite(x):
        op,k=x[:2]
        if op in ('lit','reject'):return x
        if op=='loop':
            return ('loop',rewrite(k),tuple(map(rewrite,x[2])))
        if op=='if':
            return ('if',rewrite(k),tuple(map(rewrite,x[2])),tuple(map(rewrite,x[3])))
        key=k if op=='op' else remap(k)
        return (op,key,*(rewrite(y) for y in x[2:]))

    prefix.extend(map(rewrite,fn.tree[2]))
    return ('var',mapping[fn.result])
