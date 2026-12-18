"""Loop SSA, guarded induction intervals and scalar storage classes for CHN3.

Input is a structured tree of decoded CHV1 instructions. Array signatures,
bounds and operand types must all agree before replacing a loop. Gaps in
interval knowledge keep a checked access, never an unchecked assumption.
"""
from dataclasses import dataclass
from collections import Counter
from itertools import product
from b29_nest_decode import LAND,LOR,CHECK_BYTE

class Reject(ValueError):
    pass

def exprs(x):
    yield x
    if x[0]=='at':
        yield from exprs(x[2])
    if x[0]=='op':
        for y in x[2:]:yield from exprs(y)

def walk(stmt):
    yield stmt
    if stmt[0] in ('loop','if','block'):
        for body in stmt[2:]:
            for s in body:yield from walk(s)

def terms(node):
    if node[0] in ('resume','reject'):return ()
    if node[0]=='set':return (node[2],)
    if node[0]=='store':return node[2:]
    return (node[1],)

def writes(stmt):
    return {s[1] for s in walk(stmt) if s[0]=='set'}

def signed(x):
    return x if x<(1<<63) else x-(1<<64)

def axis(node):
    """Return the canonical signed IV, step, limit and inclusive flag."""
    _,test,body=node
    if not body:raise Reject('empty loop')
    reverse=False
    while test[0:2]==('op',26) and test[3]==('lit',0):
        reverse=not reverse;test=test[2]
    if test[:2]!=('op',67):raise Reject('not a signed counted loop')
    last=body[-1]
    if last[0]!='set':raise Reject('no induction tail')
    slot=last[1]
    x=('var',slot)
    if any(slot in writes(s) for s in body[:-1]):raise Reject('mutable induction')
    if test[2]==x:step,limit=1,test[3]
    elif test[3]==x:step,limit=-1,test[2]
    else:raise Reject('induction and test disagree')
    if reverse:step=-step
    rhs=last[2]
    if rhs[:2] not in (('op',62),('op',63)):
        raise Reject('not additive')
    a,b=rhs[2:]
    if rhs[1]==62 and b==x:a,b=b,a
    if a!=x or b[0]!='lit':raise Reject('dynamic stride')
    delta=signed(b[1])*(1 if rhs[1]==62 else -1)
    if step*delta<=0 or abs(delta)>0x7fffffff:
        raise Reject('unproven stride')
    step=delta
    changed=writes(node)
    if any((v[0]=='var' and v[1] in changed) or v[0]=='at' for v in exprs(limit)):
        raise Reject('unstable bound')
    return slot,step,limit,reverse

class Types:
    def __init__(self,tree):
        self.local=set();self.arrays=set();self.out=set();self.fp=0
        self.cls={};self.pairs=[]
        for s in walk(tree):
            if s[0]=='set':
                self.local.add(s[1]);self.assign(s[1],s[2])
            elif s[0]=='store':
                self.arrays.add(s[1]);self.out.add(s[1])
                self.require(s[2],'i');self.assign(s[1],s[3])
            elif s[0] not in ('resume','reject'):self.require(s[1],'i')
        if self.local & self.arrays:raise Reject('array handle reassigned or used as scalar')

        for _ in range(len(self.pairs)+1):
            old=len(self.cls)
            for a,b in self.pairs:
                if a in self.cls:self.bind(b,self.cls[a])
                elif b in self.cls:self.bind(a,self.cls[b])
            if old==len(self.cls):break
        for s in self.arrays|self.local:self.cls.setdefault(s,'i')
    def bind(self,s,t):
        if self.cls.setdefault(s,t)!=t:raise Reject('mixed scalar types')
    def assign(self,s,e):
        t=self.typeof(e)
        if isinstance(t,int):self.pairs.append((s,t))
        elif t:self.bind(s,t)
    def require(self,x,t):
        k=self.typeof(x)
        if isinstance(k,int):self.bind(k,t)
        elif k and k!=t:raise Reject('incompatible operation')
    def typeof(self,x):
        t=x[0]
        if t=='lit':return None
        if t=='var':self.local.add(x[1]);return x[1]
        if t in ('at','len'):
            self.arrays.add(x[1])
            if t=='len':return 'i'
            self.require(x[2],'i')
            return x[1]
        if t!='op':raise Reject('invalid expression')
        op=x[1]
        if 69<=op<=74 or 76<=op<=79:self.fp+=1
        for y in x[2:]:self.require(y,'f' if 69<=op<=74 or op in (77,79) else 'i')
        return 'f' if op in (69,70,71,72,76,78) else 'i'

@dataclass(frozen=True)
class Value:
    num:int
    span:tuple|None

class Analysis:
    """Place phi parameters on backedges and joins. Transfer values and
    intervals by definition number. Guards use only entry-state symbols."""
    def __init__(self,tree,leaf=None):
        self.tree=tree
        self.leaf=leaf
        self.types=Types(tree)
        self.stats=Counter()
        self.lines=[]; self.memo={}; self.phi=[];self.defs={};self.uses={}
        self.indices={};self.loops={};self.safe=set();self.vary=set()
        self.order=set();self.origins={}
        self.spans={};self.strides={}
        self.written=writes(tree)
        self.resumes=tuple(dict.fromkeys(s[1] for s in walk(tree) if s[0]=='resume'))
        if len(self.resumes)>8:raise Reject('too many side exits')
        if not self.written and not self.types.out:raise Reject('no changing state')
        self.stats['scalar_regions']=int(not self.types.arrays)
        for node in walk(tree):
            for t in terms(node):
                for e in exprs(t):
                    if e[0]!='op':continue
                    if e[1] in (LAND,LOR):self.stats['short_circuits']+=1
                    if e[1]==61:self.stats['bit_ops']+=1
                    if e[1] in (24,25,65,66,CHECK_BYTE):
                        self.stats['div_or_byte']+=1
        self.env={i:self.define(i,'input',(f'v{i}',f'v{i}') if self.types.cls[i]=='i' and i<64 else None)
                  for i in sorted(self.types.local)}
        if leaf:
            for i in self.env:
                if i>leaf.arity:self.env[i]=self.define(i,'scratch',None)
            self.block(tree[2],0)
        else:
            self.block((tree,),0)
        if len(self.lines)>2600:raise Reject('range proof budget')
        # Keep established straight-line integer streams and cheap counted
        # loops on their existing paths. They need no whole-region undo.
        if (self.stats['loops']==1 and not self.types.fp and not self.stats['bit_ops']
                and not self.stats['dynamic_loops'] and not self.stats['strided_loops']
                and not (self.stats['div_or_byte'] and not self.types.arrays)
                and not self.vary and not any(s[0]=='if' for s in walk(tree))
                and not any(i>=64 for i in self.written)):
            raise Reject('existing straight-line integer path')
    def define(self,s,kind,span):
        n=len(self.defs)+1
        self.defs[n]=(s,kind)
        return Value(n,span)
    def merge(self,slot,kind,left,right,v):
        self.phi.append((v.num,slot,kind,left.num,right.num))
    def tmp(self,code):
        if code in self.memo:return self.memo[code]
        name='g'+str(len(self.memo))
        self.lines.append(f'const W {name}=({code});')
        self.memo[code]=name
        return name
    def guard(self,l,h):
        self.lines.append(f'if (({l})<IMIN || ({h})>IMAX) return 0;')
        return l,h
    def combine(self,op,x,y):
        a,b=x;c,d=y
        t=self.tmp
        if op==62:return self.guard(t(f'(W)({a})+({c})'),t(f'(W)({b})+({d})'))
        if op==63:return self.guard(t(f'(W)({a})-({d})'),t(f'(W)({b})-({c})'))
        if op==64:
            def mult(i,j):return t(f'(W)({i})*({j})')
            if c==d and c.isdecimal():return self.guard(mult(a,c),mult(b,c))
            ps=list(dict.fromkeys(mult(i,j) for i,j in product(x,y)))
            lo=hi=ps[0]
            for p in ps[1:]:
                lo=t(f'minw({lo},{p})');hi=t(f'maxw({hi},{p})')
            return self.guard(lo,hi)
    def index(self,node,span):
        s=node[1]
        self.stats['access']+=1
        if span:
            l,h=span
            self.lines.append(f'if (({l})<0 || ({h})>=n{s}) return 0;')
            self.indices[id(node)]=span
            self.stats['hoisted']+=1
        else:self.vary.add(id(node))
    def expr(self,x):
        bounds=self.value_bounds(x)
        if bounds:self.spans[id(x)]=bounds
        return bounds
    def value_bounds(self,x):
        op,k=x[:2]
        if op=='lit':
            v=signed(k)
            if abs(v)>=1<<62:return None
            return str(v),str(v)
        if op=='var':
            v=self.env[k]
            self.uses[id(x)]=v.num
            return v.span
        if op=='len':return f'n{k}',f'n{k}'
        if op=='at':
            self.index(x,self.expr(x[2]))
            return None
        spans=[self.expr(v) for v in x[2:]]
        if k==CHECK_BYTE:return '0','255'
        # Signed division is monotone for a positive integer divisor.
        # Endpoints were checked as int64 before reaching this operation.
        if k==65 and spans[0] and x[3][0]=='lit' and 0<x[3][1]<(1<<63):
            d=x[3][1]
            return tuple(self.tmp(f'((I)({v}))/{d}LL') for v in spans[0])
        if k in (62,63,64) and all(spans):
            self.safe.add(id(x))
            l,h=self.combine(k,*spans)
            # Relational information for triangular loops: while i < n
            # proves n-i >= 1, including when n is itself an outer IV.
            if k==63 and x[2][0]==x[3][0]=='var':
                pair=(self.env[x[2][1]].num,self.env[x[3][1]].num)
                if pair in self.order:l=self.tmp(f'maxw({l},1)')
                if pair[::-1] in self.order:h=self.tmp(f'minw({h},-1)')
            return l,h
        return None
    def dynamic(self,node,depth):
        # A dynamic backedge invalidates every definition that can be
        # assigned in its body, including an assignment in a nested arm.
        # Neither a first-trip value nor a previous outer IV range is
        # evidence for a dynamically evolving loop-carried value.
        self.stats['dynamic_loops']+=1
        self.loops[id(node)]=None
        outer=self.env.copy()
        changed=sorted(writes(node))
        header={s:self.define(s,'dynamic phi',None) for s in changed}
        self.env.update(header)
        self.expr(node[1])
        self.block(node[2],depth+1)
        for s in changed:
            self.merge(s,'backedge',outer[s],self.env[s],header[s])
            self.env[s]=self.define(s,'exit',None)

    def block(self,body,depth):
        for node in body:
            op,k=node[:2]
            if op=='set':
                value=self.expr(node[2])
                definition=self.define(k,'set',value if self.types.cls[k]=='i' else None)
                rhs=node[2]
                if value and rhs[:2]==('op',62) and rhs[2][0]=='var' and rhs[3][0]=='lit':
                    base=rhs[2][1]
                    self.origins[definition.num]=(base,self.env[base].num,signed(rhs[3][1]))
                    src=self.env[base]
                    stride,bounds=self.strides.get(src.num,(0,None))
                    if stride and bounds==src.span:
                        self.strides[definition.num]=(stride,value)
                self.env[k]=definition
            elif op=='store':
                self.index(node,self.expr(node[2]));self.expr(node[3])
            elif op=='if':
                self.expr(node[1]);before=self.env.copy()
                self.block(node[2],depth)
                then=self.env;self.env=before
                self.block(node[3],depth)
                for s,right in list(self.env.items()):
                    left=then[s]
                    if left==right:continue
                    span=None
                    if left.span and right.span:
                        span=(self.tmp(f'minw({left.span[0]},{right.span[0]})'),
                              self.tmp(f'maxw({left.span[1]},{right.span[1]})'))
                    v=self.define(s,'join',span)
                    self.merge(s,'join',left,right,v);self.env[s]=v
            elif op in ('resume','reject'):
                continue
            else:
                self.stats['loops']+=1
                self.stats['depth']=max(depth+1,self.stats['depth'])
                try:
                    s,step,limit,incl=axis(node)
                except Reject:
                    self.dynamic(node,depth)
                    continue
                start=self.env[s].span
                bound=self.expr(limit) if start else None
                if not start or not bound:
                    self.dynamic(node,depth)
                    continue
                if abs(step)!=1:self.stats['strided_loops']+=1
                if step>0:
                    lo=start[0];hi=bound[1] if incl else self.tmp(f'(W)({bound[1]})-1')
                    self.lines.append(f'if ((W)({hi})+{step}>IMAX) return 0;')
                else:
                    lo=bound[0] if incl else self.tmp(f'(W)({bound[0]})+1');hi=start[1]
                    self.lines.append(f'if ((W)({lo})+({step})<IMIN) return 0;')
                self.lines.append(f'if (({lo})>({hi})) return 0;')
                # A non-unit IV cannot reach an arbitrary endpoint. Carry
                # congruence only through checked translations with the
                # original endpoints. Narrowing an enclosing interval can
                # change its residue and invalidates this proof.
                d=abs(step)
                stride,span=self.strides.get(self.env[s].num,(0,None))
                aligned=d>1 and (start[0]==start[1] or
                    (stride and stride%d==0 and span==start))
                if aligned:
                    rem=self.tmp(f'((U)({hi})-(U)({lo}))%{d}ULL')
                    if step>0:hi=self.tmp(f'(W)({hi})-({rem})')
                    else:lo=self.tmp(f'(W)({lo})+({rem})')
                # Limit deferred floating faults. Inner loops stay vectorizable
                # and the enclosing loop checks the fault flag every iteration.
                if self.types.fp and self.types.arrays and not any(t is not node and t[0]=='loop' for t in walk(node)):
                    self.lines.append(f'if ((W)({hi})-({lo})>1048575) return 0;')
                self.loops[id(node)]=(s,step,limit,incl)
                outer=self.env.copy()
                changed=sorted(writes(node))
                header={}
                for idx in changed:
                    v=self.define(idx,'iv' if idx==s else 'phi',(lo,hi) if idx==s else None)
                    self.env[idx]=header[idx]=v
                if aligned:self.strides[header[s].num]=(d,(lo,hi))
                if not incl and limit[0]=='var':
                    ids=(self.env[limit[1]].num,header[s].num)
                    self.order.add(ids if step>0 else ids[::-1])
                self.expr(node[1])
                # j=i+c; while j < n implies i <= n-1-c on every
                # reachable iteration. The narrower span is body-local.
                origin=self.origins.get(outer[s].num)
                if origin is not None:
                    base,identity,c=origin
                    v=self.env[base]
                    if v.num==identity and v.span:
                        l,h=v.span
                        if step>0:h=self.tmp(f'minw({h}, (W)({hi})-({c}))')
                        else:l=self.tmp(f'maxw({l}, (W)({lo})-({c}))')
                        self.lines.append(f'if (({l})>({h})) return 0;')
                        self.env[base]=Value(identity,(l,h))
                self.block(node[2],depth+1)
                if origin is not None and base not in changed:self.env[base]=outer[base]
                for idx in changed:
                    self.merge(idx,'backedge',outer[idx],self.env[idx],header[idx])
                    # Values that escape a loop include the zero-iteration case.
                    self.env[idx]=self.define(idx,'exit',None)
