"""Cache schedules for proven, independently addressable output columns.

This module never reads a source name or source text. Its inputs are decoded
and type/range-checked operations. The caller guards non-aliasing of arrays,
slot limits, index arithmetic, and whole-region replay on floating faults.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Callable

ZERO = ('lit', 0)
ONE = ('lit', 1)


@dataclass(frozen=True, slots=True)
class Axis:
    var: int
    limit: tuple
    body: tuple


@dataclass(frozen=True, slots=True)
class Plan:
    row: Axis | None
    col: Axis
    red: Axis
    col_start: tuple
    red_start: tuple
    before: tuple
    update: tuple
    after: tuple
    interchanged: bool
    separate_init: bool = False

    @property
    def depth(self):
        return 3 if self.row else 2

    @property
    def vector(self):
        return True


def axis(loop):
    if len(loop) != 3 or loop[0] != 'loop' or not loop[2]:
        return
    test, body = loop[1:]
    if len(test) != 4 or test[:2] != ('op',67) or test[2][0] != 'var':
        return
    v = test[2][1]
    inc = body[-1]
    if (inc != ('set', v, ('op',62,('var',v),ONE)) and
            inc != ('set', v, ('op',62,ONE,('var',v)))):
        return
    return Axis(v,test[3],tuple(body[:-1]))


def invariant(e, changing):
    # Bounds cannot read payloads or perform trapping helpers. A direct
    # load or literal is sufficient. Nested plans can use the outer IV.
    if e[0] == 'var':
        return e[1] not in changing
    if e[0] == 'lit':
        return 0 <= e[1] < (1 << 63)
    if e[0] == 'len':
        return e[1] not in changing
    if e[0] == 'op' and e[1] in (62,63,64) and len(e)==4:
        return invariant(e[2],changing) and invariant(e[3],changing)
    return False


def column_index(idx, col, red):
    # c[j] or c[base+j], with one proven unit coefficient; no reduction
    # variable in the offset. Indices cannot wrap in guarded regions.
    if idx==('var',col):
        return True
    if idx[:2]==('op',62) and len(idx)==4:
        return any(x==('var',col) and invariant(y,{col,red})
                   for x,y in [(idx[2],idx[3]),(idx[3],idx[2])])
    return False


def rectangular_index(idx, i, j, stop):
    # For a zero based inner axis with extent N, pitch >= N proves disjoint
    # rows even when N is supplied at run time. The outer start can be nonzero.
    if idx[:2]!=('op',62) or len(idx)!=4:
        return False
    for x,y in [(idx[2],idx[3]),(idx[3],idx[2])]:
        if y!=('var',j) or x[:2]!=('op',64) or len(x)!=4:
            continue
        for row,pitch in [(x[2],x[3]),(x[3],x[2])]:
            if row!=('var',i):
                continue
            if pitch==stop:
                return True
            if (pitch[0]=='lit' and stop[0]=='lit' and
                    0<stop[1]<=pitch[1]<(1<<63)):
                return True
    return False


def checked_store(stmt, dst, idx, exclude=None, recurrence=False):
    if len(stmt)!=4 or stmt[:3]!=('store',dst,idx):
        return False
    pending=[stmt[3]]
    reads_dst=reads_other=False
    while pending:
        e=pending.pop()
        if e[0]=='at':
            if e[1]==dst:
                if e[2]!=idx:
                    return False
                reads_dst=True
            else:
                reads_other=True
            pending.append(e[2])
        elif e[0]=='op':
            if e[1] not in (21,22,23,61,62,63,64,69,70,71,72,76):
                return False
            pending.extend(e[2:])
        elif e[0] in ('var','len'):
            if e[1]==exclude:
                return False
        elif e[0]!='lit':
            return False
    return not recurrence or (reads_dst and reads_other)


def pair(first, start):
    # A pair consists of optional pointwise stores, the inner counter
    # assignment, a loop containing one update, and optional pointwise stores.
    body=first.body
    pos=[k for k,s in enumerate(body) if s[0]=='loop']
    if len(pos)!=1 or not pos[0]:
        return
    k=pos[0]
    second=axis(body[k])
    if not second or first.var==second.var or len(second.body)!=1:
        return
    initial=body[k-1]
    if initial[:2]!=('set',second.var):
        return
    changing={first.var,second.var}
    if (not invariant(first.limit,changing) or not invariant(second.limit,changing)
            or not invariant(initial[2],changing)):
        return
    update=second.body[0]
    if len(update)!=4 or update[0]!='store':
        return
    dst,idx=update[1:3]
    if dst in changing or not checked_store(update,dst,idx,recurrence=True):
        return
    before,after=body[:k-1],body[k+1:]
    if column_index(idx,first.var,second.var):
        if not all(checked_store(s,dst,idx,second.var) for s in before+after):
            return
        return Plan(None,first,second,start,initial[2],before,update,after,True)
    if column_index(idx,second.var,first.var) and not before and not after:
        return Plan(None,second,first,initial[2],start,(),update,(),False)


def triple(outer):
    body=outer.body
    if len(body) not in (2,4):
        return
    first=axis(body[-1])
    if not first or body[-2][:2]!=('set',first.var):
        return
    p=pair(first,body[-2][2])
    if not p or p.col_start!=ZERO:
        return
    i,j,k=outer.var,p.col.var,p.red.var
    ivs={i,j,k}
    if len(ivs)!=3 or not all(invariant(b,ivs) for b in
            (outer.limit,p.col.limit,p.red.limit,p.red_start)):
        return
    dst,idx=p.update[1:3]
    if dst in ivs or not rectangular_index(idx,i,j,p.col.limit):
        return
    before=p.before
    if len(body)==4:
        # Distributed initialization, e.g. scaling an entire row before
        # the first reduction step. Execute even on an empty reduction.
        init=axis(body[1])
        if (p.interchanged or not init or body[0]!=('set',j,ZERO) or
                init.var!=j or init.limit!=p.col.limit or not init.body or
                not all(checked_store(s,dst,idx,k) for s in init.body)):
            return
        before=init.body
    return Plan(outer,p.col,p.red,p.col_start,p.red_start,before,
                p.update,p.after,p.interchanged,len(body)==4)


def match(loop):
    """Return a dependence-proven schedule, or None for ordinary lowering."""
    try:
        first=axis(loop)
        if first:
            return triple(first) or pair(first,('var',first.var))
    except (TypeError,ValueError,IndexError,RecursionError):
        return None


def emit(plan:Plan, expr:Callable, stmt:Callable, simd:str='', check:str='') -> list[str]:
    """Emit a strip-mined pointwise initialization, reduction and epilogue.

    Tile endpoints use a positive unsigned distance before adding width.
    This also covers an upper bound equal to INT64_MAX. The user's scalar
    counter slots are assigned exactly as in the original zero-trip cases.
    """
    lines=['{']
    add=lines.append
    i='v'+str(plan.row.var) if plan.row else None
    j='v'+str(plan.col.var)
    k='v'+str(plan.red.var)

    def bound(name, value):
        add(f'const long long {name}=({value});')

    def tile(axis, width):
        add(f'for(long long {axis}b={axis}s; {axis}b<{axis}e; ){{')
        bound(axis+'l', f'(unsigned long long){axis}e-(unsigned long long){axis}b>{width} ? {axis}b+{width} : {axis}e')

    def close(axis):
        add(f'{axis}b={axis}l; }}')

    def rows():
        if i:
            add(f'for({i}=ib; {i}<il; ++{i}){{')

    def cols(body):
        if simd:
            add(simd)
        add(f'for({j}=jb; {j}<jl; ++{j}){{')
        for op in body:
            chunk=stmt(op)
            lines.extend([chunk] if isinstance(chunk,str) else chunk)
        add('}')

    if i:
        bound('is',i)
        bound('ie',expr(plan.row.limit))
        add('if(is<ie){')
    # Only evaluate an inner bound if its source loop is reached. The
    # separate pointwise initializer, if present, reaches j regardless of k.
    if not plan.interchanged:
        bound('ks',expr(plan.red_start))
        bound('ke',expr(plan.red.limit))
        if not plan.separate_init:
            add('if(ks<ke){')
    bound('js',expr(plan.col_start))
    bound('je',expr(plan.col.limit))
    if plan.interchanged:
        add('if(js<je){')
        bound('ks',expr(plan.red_start))
        bound('ke',expr(plan.red.limit))
    # 8 rows x 64 contiguous columns, 32 reduction steps per panel.
    # Rows and columns are disjoint. Every (i,j) sees k in source order.
    if i:
        tile('i',8)
    tile('j',64)
    if plan.before:
        rows()
        cols(plan.before)
        if i:
            add('}')
    tile('k',32)
    rows()
    add(f'for({k}=kb; {k}<kl; ++{k}){{')
    cols((plan.update,))
    add('}')
    if i:
        add('}')
    if check:add(check)
    close('k')
    if plan.after:
        rows()
        cols(plan.after)
        if i:
            add('}')
    if check:add(check)
    close('j')
    if i:
        close('i')

    if plan.interchanged:
        add(f'{k}=ks<ke?ke:ks; {j}=je; }} else {{ {j}=js; }}')
    else:
        if plan.separate_init:
            add(f'{j}=js<je?je:js;')
        else:
            add(f'{j}=js<je?je:js; }}')
        add(f'{k}=ks<ke?ke:ks;')
    if i:
        add(f'{i}=ie; }}')
    lines.append('}')
    return lines
