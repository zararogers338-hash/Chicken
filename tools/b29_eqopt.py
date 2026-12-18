"""Decode a bounded, checked signed predicate and prove its loop normal form.

Original PCs, root calls, overflow and diagnostics stay on the slow path.
No source-pattern search, temporary instruction edits or trusted CLI ranges.
"""
import os
from kun_ir import Bound, LoopIR
from kun_map25 import local, root_helper
from kun_count271 import store
from kun_arrays271 import reset
from kun_equiv import symbolic

ONE = ("num", 1)
U32 = (1 << 32) - 1


def term(bound):
    if bound.kind == "imm":
        return ("num", bound.value)
    return ("var", bound.kind + str(bound.value))


def predicate(c, p, tail, helpers, linked):
    """Read a small postfix expression. No effects except verified length roots."""
    stack, leaves = [], []
    end = min(tail, p + 40)
    while p < end:
        op, v = c[p]
        k = local(c, p)
        if k:
            p += 4
            kind = "var"
            if (p+2 < end and c[p] == (34,0) and c[p+1][0] == 30
                    and c[p+2] == (19,0)):
                target = c[p+1][1]
                if helpers.get(target) != "gc_hold_heap" and (linked or not root_helper(c,target)):
                    raise ValueError("unknown length helper")
                p += 3
                kind = "len"
            bound = Bound(kind, k)
        elif op == 16:
            bound = Bound("imm", v)
            p += 1
        elif op in (62, 63, 67, 26) and len(stack) >= 2:
            right, left = stack.pop(), stack.pop()
            expr = ({62:"+",63:"-",67:"<",26:"=="}[op], left, right)
            p += 1
            if op in (67,26):
                if stack:
                    break
                while p+1 < end and c[p:p+2] == [(16,0),(26,0)]:
                    expr = ("!", expr)
                    p += 2
                return p, expr, leaves
            stack.append(expr)
            continue
        else:
            break
        leaves.append(bound)
        stack.append(term(bound))
        if len(leaves) > 4:
            break
    raise ValueError("unsupported or effectful predicate")


def normal(expr, leaves, index, enable):
    iv = Bound("var",index)
    i = term(iv)
    if leaves.count(iv) != 1 or any(x.kind == "len" and x.value == index for x in leaves):
        raise ValueError("counter is not a simple induction variable")
    other = [x for x in leaves if x != iv]
    if len(other) == 1 and expr == ("<",i,term(other[0])):
        return other[0], "direct", False
    if not enable:
        raise ValueError("equivalence disabled")
    if len(other) == 1:
        n = term(other[0])
        if expr in (("!",("==",i,n)), ("!",("==",n,i))):
            # i != n agrees only from a strictly smaller entry, with unit step.
            return other[0], "unit-ne", True

    # Candidate generation is separate from proof. There must be only one
    # invariant limit, with no load that could be lost by simplifying.
    variables = [x for x in other if x.kind != "imm"]
    if len(variables) > 1:
        raise ValueError("multiple invariant inputs")
    if variables:
        k = variables[0]
        candidates = [k]
        if k.kind == "var":
            candidates.append(Bound(k.kind, k.value, True))
    else:
        candidates = [Bound("imm", x.value+d) for x in other
                      for d in (0,1,-1) if 0 <= x.value+d <= U32]
    for candidate in candidates:
        n = term(candidate)
        end = ("+",n,ONE) if candidate.inclusive else n
        # The producer must check both counter and limit before accepting a
        # transformed header. Include the failing exit test in the proof box.
        ranges = {i[1]:(0,U32)}
        if variables:
            ranges[n[1]] = (0,U32-int(candidate.inclusive))
        if symbolic(expr, ("<",i,end), ranges):
            return candidate, "checked-int64", True
    # Derive an exclusive limit for bounded look-ahead, including reversed
    # comparisons. Prove the entire original expression, not just a suffix.
    # The consuming path checks the unadjusted inputs, the adjustment, and
    # the terminating test. No trusted input ranges are taken from the CLI.
    if os.getenv("KUN_B29_WINDOWS") != "off":
        from b29_memory import MAX_SHIFT
        shifts = {x.value+d for x in other if x.kind=="imm" for d in (-1,0,1)}
        for base in variables or other:
            n = term(base)
            for k in sorted(shifts):
                if not 1 <= k <= MAX_SHIFT:
                    continue
                if base.kind == "imm" and base.value <= k:
                    continue
                if symbolic(expr, ("<",i,("-",n,("num",k))), ranges):
                    return Bound(base.kind,base.value,trim=k), "trimmed-int64", True
    raise ValueError("no safe normalized bound")


def decode(e, region, enable):
    c = e.code
    first, stop = region.head, region.stop
    tail = stop-12
    if first+6 >= tail:
        raise ValueError("short backedge")
    index = store(c, stop-6)
    if not index or c[tail+5] != (62,0):
        raise ValueError("not a checked unit increment")
    forward = local(c,tail) == index and c[tail+4] == (16,1)
    if not forward and not (enable and c[tail] == (16,1) and local(c,tail+1) == index):
        raise ValueError("unsupported step")
    p, expr, items = predicate(c,first,tail,e.gc_hints,e.linked_kun)
    bound, proof, guarded = normal(expr,items,index,enable)
    if not forward and proof == "direct":
        proof = "commuted-step"
    join = -1
    other = 0
    if enable and c[p] == (34,0) and c[p+1][0] == 29 and c[p+2] == (35,0):
        join = c[p+1][1]
        p, right, extra = predicate(c,p+3,tail,e.gc_hints,e.linked_kun)
        if p != join:
            raise ValueError("unverified short circuit")
        if expr == right and not any(x.kind == "len" for x in items):
            proof = "idempotent"
        elif bound.kind == "len" and proof in ("direct","commuted-step"):
            b2, p2, _ = normal(right,extra,index,False)
            if b2.kind != "len" or p2 != "direct":
                raise ValueError("unverified second length")
            # Both lengths must name live arrays in the ordered body. The
            # second must cover the first. Account for TWO temporary roots.
            other = b2.value
            proof = "two-lengths"
        else:
            raise ValueError("multiple tests")
    if bound.kind == "len":
        if not reset(c,p) or (e.linked_kun and e.gc_hints.get(c[p][1]) != "gc_reset"):
            raise ValueError("unknown root reset")
        p += 1
    if c[p] != (29,region.exit) or p+1 > tail:
        raise ValueError("noncanonical exit")
    # No external edge may jump into the condition or the middle of a step.
    edges = e.flow.incoming
    if (any(edges[z] != int(z == join) for z in range(first+1,p+1))
            or any(edges[z] for z in range(tail+1,stop+1))):
        raise ValueError("foreign edge")
    return LoopIR(region,index,bound,p+1,tail,proof,guarded,join,other)
