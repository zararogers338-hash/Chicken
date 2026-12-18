"""Decode structured numeric regions from final CHV1, in bytecode PC space.

Only already verified helper targets may be abstracted. The caller must guard
all referenced scalar KFC arrays and range-check every checked operation, or
replay the original instructions on failure. Heads and regenerated expressions
do not depend on names, whitespace, input dimensions or source annotations.
"""
from collections import Counter
from kun_map25 import local
from kun_count271 import store

# Negative operators are internal to the recovered structured tree. They
# cannot be supplied as CHV1 opcodes. Keep short-circuit order in the IR.
LAND,LOR,CHECK_BYTE,CHECK_NONNEG=-1,-2,-3,-4
MAX_REGION = 4096
MAX_DEPTH = 12
MAX_OPERANDS = 40
MAX_HOLDS = 48
MAX_EXPR = 48
U64 = (1 << 64) - 1
BINARY = frozenset((21,22,23,26,27,61,62,63,64,67,69,70,71,73,74))
INDEX_ERROR = (30,16,16,30,30,30,30,30,30,28)
DIV_ERROR = (30,16,16,30,30,30,28)


class Reject(ValueError):
    pass


def heads(e):
    """Find backward JMPs, including outer loops longer than Flow's 640 PCs."""
    if e.flow.tape or not e.gc_hints or getattr(e,'linked_kun',False):
        return ()
    return tuple(sorted({arg for pc,(op,arg) in enumerate(e.code)
                         if op==28 and 0<pc-arg<=MAX_REGION}))


def binary(op,left,right):
    if op in (21,22,23) and left[0]==right[0]=='lit':
        # Wide constants are assembled by unchecked unsigned operations.
        x,y=left[1],right[1]
        return ('lit',(x+y if op==21 else x-y if op==22 else x*y) & U64)
    return ('op',op,left,right)


class Decoder:
    def __init__(self,e,head):
        self.e=e
        self.code=e.code
        self.head=head
        self.end=min(head+MAX_REGION+1,len(e.code))
        self.pc=head
        self.edges=Counter()
        self.leaf=False
        self.loopable=False
        self.effects=set()
        self.next_local=64
        self.calls=0
        self.call_depth=0

    def fresh(self):
        if self.next_local>=320:self.reject('virtual local budget')
        self.next_local+=1
        return self.next_local-1

    def reject(self,why):
        raise Reject(f"{self.pc}: {why}")

    def call(self,pc,name):
        if pc<self.end:
            op,arg=self.code[pc]
            return op==30 and self.e.gc_hints.get(arg)==name
        return False

    def skip_cold(self,jz,pattern,end):
        """Only the checked exceptional edge can bypass the error code."""
        c=self.code
        target=jz+1+len(pattern)
        if (target>=end or c[jz]!=(29,target) or
                tuple(op for op,_ in c[jz+1:target])!=pattern):
            self.reject("unverified diagnostic branch")
        self.edges[target]+=1
        self.pc=target

    def statement(self,end,depth,outer=False):
        # No entry values leak onto this expression stack, including across
        # joins. 'ref' is internal and must be consumed by len, at or store.
        start=self.pc
        c=self.code
        stack=[]
        levels=[]
        holds=0
        logical_edges=[]
        prefix=[]

        def take():
            if not stack or stack[-1][0]=='ref':
                self.reject("missing scalar operand")
            return stack.pop(),levels.pop()

        def push(expr,level=1):
            if len(stack)>=MAX_OPERANDS or level>MAX_EXPR:
                self.reject("expression too deep")
            stack.append(expr)
            levels.append(level)

        def complete(node):
            if stack or logical_edges:
                self.reject("unbalanced statement")
            if holds:
                if self.pc>=end or not self.call(self.pc,'gc_reset'):
                    self.reject("unbalanced temporary roots")
                self.pc+=1
            if prefix:return ('batch',tuple(prefix)+(node,))
            return node

        while self.pc<end:
            p=self.pc
            # Pair every pending conditional with its own join. Nested
            # conjunctions/disjunctions can end at a common destination.
            while logical_edges and logical_edges[-1][0]==p:
                _,kind,left,l=logical_edges.pop()
                right,r=take()
                push(('op',kind,left,right),max(l,r)+1)
            if logical_edges and logical_edges[-1][0]<p:
                self.reject('missed short-circuit join')
            op,v=c[p]
            slot=local(c,p)
            if slot:
                self.pc+=4
                if self.pc+1<end and c[self.pc]==(34,0) and self.call(self.pc+1,'gc_hold_heap'):
                    holds+=1
                    if holds>MAX_HOLDS:
                        self.reject("too many temporary roots")
                    self.pc+=2
                    if self.pc<end and c[self.pc]==(19,0):
                        self.pc+=1
                        push(('len',slot))
                    else:
                        push(('ref',slot))
                else:
                    push(('var',slot))
            elif op==16:
                self.pc+=1
                push(('lit',v))
            elif (op,v)==(17,1) and p==start and p>=self.head+6 and not self.e.flow.incoming[p] and store(c,p-6):
                # Local forwarding replaces an immediately repeated read
                # with LOAD 1. Accept only the proven preceding local store.
                self.pc+=1
                push(('var',store(c,p-6)))
            elif op in BINARY or op in (24,25,65,66):
                right,r=take()
                left,l=take()
                self.pc+=1
                push(binary(op,left,right),max(l,r)+1)
            elif op in (76,77,78,79) and v==0:
                x,l=take()
                self.pc+=1
                push(('op',op,x),l+1)
            elif (op,v)==(34,0):
                # Preserve short-circuit order as nested conditional blocks.
                logical=None
                if p+2<end and c[p+1][0]==29 and c[p+2]==(35,0):
                    logical,branch='and',p+1
                elif (p+4<end and c[p+1:p+3]==[(16,0),(26,0)] and
                      c[p+3][0]==29 and c[p+4]==(35,0)):
                    logical,branch='or',p+3
                if logical:
                    if len(stack)!=1 or len(logical_edges)>=12:
                        self.reject('complex conditional')
                    left,l=take()
                    join=c[branch][1]
                    if not branch+2<join<end or (logical_edges and join>logical_edges[-1][0]):
                        self.reject("short circuit out of region")
                    logical_edges.append((join,LAND if logical=='and' else LOR,left,l))
                    self.edges[join]+=1
                    self.pc=branch+2
                    continue
                if c[p+1:p+5]==[(16,256),(27,0),(16,0),(26,0)]:
                    x,l=take()
                    self.skip_cold(p+5,DIV_ERROR,end)
                    push(('op',CHECK_BYTE,x),l+1)
                    continue
                if c[p+1:p+3]==[(16,0),(67,0)] and p+3<end and c[p+3][0]==29:
                    x,l=take()
                    self.skip_cold(p+3,DIV_ERROR,end)
                    push(('op',CHECK_NONNEG,x),l+1)
                    continue
                if c[p+1:p+4]==[(16,0),(76,0),(74,0)]:
                    jz=p+4
                    allowed=(72,)
                elif c[p+1:p+3]==[(16,0),(26,0)]:
                    jz=p+3
                    allowed=(24,25,65,66)
                elif stack and stack[-1][0] in ('lit','var'):
                    # The local optimizer can reuse a just-read leaf in a
                    # second pure expression. Never duplicate a whole tree.
                    push(stack[-1])
                    self.pc+=1
                    continue
                else:
                    self.reject("unknown duplication")
                self.skip_cold(jz,DIV_ERROR,end)
                div,imm=c[self.pc]
                if div not in allowed or imm:
                    self.reject("unmatched denominator check")
                right,r=take()
                left,l=take()
                self.pc+=1
                push(('op',div,left,right),max(l,r)+1)
            elif self.call(p,'hcl_index'):
                index,l=take()
                if not stack or stack[-1][0]!='ref':
                    self.reject("unrooted array")
                array=stack.pop()[1]
                levels.pop()
                self.skip_cold(p+1,INDEX_ERROR,end)
                if c[self.pc]!=(19,0):
                    self.reject("non-reading index")
                self.pc+=1
                push(('at',array,index),l+1)
            elif (op,v)==(18,5) and self.call(p+1,'hcl_index'):
                val,_=take()
                index,_=take()
                if not stack or stack[-1][0]!='ref':
                    self.reject("unrooted store")
                array=stack.pop()[1]
                levels.pop()
                self.skip_cold(p+2,INDEX_ERROR,end)
                if c[self.pc:self.pc+2]!=[(17,5),(20,0)]:
                    self.reject("unexpected store tail")
                self.pc+=2
                return complete(('store',array,index,val))
            elif (op,v)==(18,1) and store(c,p):
                x,_=take()
                self.pc+=6
                return complete(('set',store(c,p),x))
            elif self.leaf and c[p:p+4]==[(17,0),(19,0),(18,0),(31,0)]:
                value,_=take()
                self.pc+=4
                return complete(('yield',value))
            elif self.call(p,'gc_reset') and p+1<end and (
                    c[p+1][0]==29 or (self.leaf and c[p+1:p+5]==[(17,0),(19,0),(18,0),(31,0)])):
                if logical_edges:self.reject('unverified short-circuit target')
                self.pc+=1
                holds=0
            elif op==30 and v in getattr(self.e,'nest_leaves',{}):
                from b29_nest_leaf import expand
                fn=self.e.nest_leaves[v]
                if logical_edges or len(stack)<fn.arity:self.reject('conditional call')
                if self.calls>=16 or fn.depth>=4:self.reject('inline budget')
                args=stack[-fn.arity:]
                del stack[-fn.arity:]
                del levels[-fn.arity:]
                # Materialize earlier reads before a write or potentially
                # unbounded helper. A fault in such an operand is earlier
                # in CHV1 execution order than any helper side effect.
                if fn.modifies or fn.nested_loop:
                    for i,expr in enumerate(stack):
                        if expr[0] not in ('var','lit','ref'):
                            tmp=self.fresh()
                            prefix.append(('set',tmp,expr))
                            stack[i]=('var',tmp)
                            levels[i]=1
                self.calls+=1
                self.call_depth=max(self.call_depth,fn.depth+1)
                out=expand(self,fn,args,prefix)
                self.pc+=1
                if self.pc<end and c[self.pc]==(35,0):
                    self.pc+=1
                    return complete(('set',self.fresh(),out))
                push(out)
            elif op==29:
                if prefix or logical_edges or len(stack)!=1 or holds or not p+1<v<=end:
                    self.reject("invalid condition boundary")
                cond,_=take()
                self.edges[v]+=1
                self.pc+=1
                jump,target=c[v-1]
                if jump==28 and target==start:
                    if self.leaf and not self.loopable:self.reject('looping accessor')
                    self.edges[target]+=1
                    if outer: self.end=v
                    body=self.sequence(v-1,depth+1)
                    self.pc=v
                    return ('loop',cond,body)
                if outer: self.reject("no backedge")
                if self.leaf and v==p+3 and c[p+1][0]==16 and c[p+2]==(44,0):
                    # Preserve the diagnostic: leave the transaction and
                    # run the original function when its exit is selected.
                    self.pc=v
                    return ('if',cond,(('reject',0),),())
                if not self.leaf and depth==1 and v==end and self.cold_tail(p+1,v):
                    if jump==28:self.edges[target]+=1
                    self.effects.add(p+1)
                    self.pc=v
                    return ('if',cond,(('resume',p+1),),())
                # A side exit resumes at the original unmodified return.
                # Accept a single local or literal, exact frame pop and RET.
                if (not self.leaf and v-p-1 in (5,8) and
                        c[v-4:v]==[(17,0),(19,0),(18,0),(31,0)] and
                        ((v-p-1==5 and c[p+1][0]==16) or
                         (v-p-1==8 and local(c,p+1)))):
                    self.pc=v
                    return ('if',cond,(('resume',p+1),),())
                if jump==28:
                    if not v<=target<=end:
                        self.reject("non-structured branch")
                    self.edges[target]+=1
                    left=self.sequence(v-1,depth+1)
                    self.pc=v
                    right=self.sequence(target,depth+1)
                else:
                    left=self.sequence(v,depth+1)
                    right=()
                node=('if',cond,left,right)
                # Preserve the small branch shapes expected by P13
                # scheduling passes, but never duplicate a virtual call.
                if not self.leaf and not right and cond[:2] in (('op',LAND),('op',LOR)):
                    if cond[1]==LAND:
                        node=('if',cond[2],(('if',cond[3],left,()),),())
                    elif len(left)==1 and left[0][0] in ('set','store'):
                        node=('if',cond[2],left,(('if',cond[3],left,()),))
                return node
            else:
                self.reject("unrecognized opcode or helper")
        self.reject("unterminated expression")

    def cold_tail(self,p,end):
        # Only the final, conditional arm of a loop can leave this way.
        # It executes in full at its original PC, including the call, GC
        # protocol and any assignment. No speculative I/O is permitted.
        code=self.code
        stop=end
        if code[stop-1]==(28,end):stop-=1
        count=0
        while p<stop:
            if local(code,p):
                p+=4
                if p+1<stop and code[p]==(34,0) and self.call(p+1,'gc_hold_heap'):
                    p+=2
            elif code[p][0]==16:p+=1
            else:break
            count+=1
        if not count or p+1>=stop or code[p][0]!=30 or code[p+1]!=(35,0):
            return False
        if code[p][1] in self.e.gc_hints or code[p][1] in getattr(self.e,'nest_leaves',{}):
            return False
        p+=2
        if p<stop and self.call(p,'gc_reset'):p+=1
        # A literal buffer/counter reset after a call.
        return p+7==stop and code[p][0]==16 and bool(store(code,p+1))

    def sequence(self,end,depth):
        if depth>MAX_DEPTH: self.reject("nesting limit")
        body=[]
        while self.pc<end:
            if self.call(self.pc,'gc_reset'):
                self.pc+=1
            else:
                stmt=self.statement(end,depth)
                if stmt[0]=='batch':body.extend(stmt[1])
                else:body.append(stmt)
        if self.pc!=end: self.reject("overlapping statement")
        return tuple(body)

    def parse(self):
        if self.head<0 or self.head>=self.end: self.reject("invalid entry")
        node=self.statement(self.end,0,True)
        if node[0]!='loop': self.reject("expected loop")
        # Include the guarded success targets, conditionals and nested
        # backedges. No other PC may enter any part of the replacement.
        for pc in range(self.head+1,self.pc):
            if self.edges[pc]!=self.e.flow.incoming[pc]:
                self.reject(f"unverified edge at {pc}")
        if self.effects:
            if not hasattr(self.e,'nest_effects'):self.e.nest_effects={}
            self.e.nest_effects[self.head]=self.effects
        if self.calls:
            self.e.nest_calls[self.head]=(self.calls,self.call_depth)
        return node,self.pc


def decode(e,head):
    """Return (loop, exclusive exit PC) for verified structured code."""
    if e.flow.tape or not e.gc_hints or getattr(e,'linked_kun',False):
        return None
    try:
        return Decoder(e,head).parse()
    except (Reject,IndexError,RecursionError):
        return None
