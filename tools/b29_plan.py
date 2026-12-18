"""One plan per original CHV1 loop entry, with conservative local fallback."""
from dataclasses import dataclass
import json
import os
import sys

from kun_ir import Flow, LoopIR, Region
from b29_eqopt import decode
from kun_equiv import Budget
import kun_arrays271
import kun_count271
import kun_map25


@dataclass(frozen=True, slots=True)
class Plan:
    kind: str
    region: Region
    ir: LoopIR | None
    payload: object


def select(e, r, loop, updates):
    head, stop = r.head, r.stop
    size = stop - head
    edges = e.flow.incoming
    if not loop and e.b29 and 110 <= size <= 190:
        from b29_maps import rehash
        migration = rehash(e,r)
        if migration:
            return Plan("count",r,None,migration)
    if loop and not loop.bound.trim and not e.flow.tape and e.kun_unit:
        if 29 <= size <= 152 and os.getenv("KUN_ARRAY_BACKEND") != "reference":
            a = kun_arrays271.recognize(e.code,e.hints,edges,loop)
            if a and e.linked_kun:
                import b29_linked
                if not b29_linked.trusted_array(e,head,r.exit):
                    a = None
            if a:
                return Plan("array", r, loop, a)
        if e.gc_hints and 36 <= size <= 192 and os.getenv("KUN_COUNT_BACKEND") != "reference":
            count = kun_count271.recognize(e,updates,loop)
            if count:
                return Plan("count", r, loop, count)
    if (e.b29 and e.gc_hints and not e.flow.tape and size >= 30
            and os.getenv("KUN_B29_STREAM") != "off"):
        import b29_stream
        stream = b29_stream.recognize(e,r,loop)
        if stream:
            return Plan("stream",r,loop,stream)
    if size > 160 or (loop and loop.bound.trim):
        return
    # Scalar promotion also works for non-Kun CHV1. In that case preserve
    # its literal operations, stack peak and frame/overflow checks.
    if loop and loop.simple_scalar and loop.proof != "direct" and loop.edges_match(edges,{}):
        pattern = e.loop_pattern(head,stop,loop)
        if pattern and e.induction(pattern[1]):
            return Plan("scalar",r,loop,pattern)
    if not any(edges[k] for k in range(head+1,r.exit)):
        pattern = e.loop_pattern(head,stop)
        if pattern:
            return Plan("scalar",r,loop if loop and loop.proof=="direct" else None,pattern)


def explain(r, ir, plan, reason):
    data = dict(pc=r.head, backedge=r.stop, line=r.source.row, function=r.source.name,
                path=plan.kind if plan else "fallback")
    if ir:
        data.update(counter=ir.index, step=1, limit=[ir.bound.kind, ir.bound.value],
                    inclusive=ir.bound.inclusive, trim=ir.bound.trim, form=ir.proof,
                    guarded=ir.guarded, body=ir.body, tail=ir.tail)
    if plan and plan.kind == "stream" and plan.payload.memory:
        mem = plan.payload.memory
        data.update(windows={str(k):[v.low,v.high] for k,v in mem.ranges.items()},
                    memory_versions=mem.versions, forwarded_loads=mem.reused,
                    read_only=mem.read_only)
    if plan and plan.kind=="scalar":
        import b29_ssa
        body=plan.payload[1]
        chosen=body if isinstance(body,b29_ssa.Plan) else b29_ssa.candidate(body)
        if chosen and chosen.egraph:
            data.update(chosen.egraph)
    if not plan:
        data["reason"] = reason
    print("B-29 IR "+json.dumps(data,sort_keys=True),file=sys.stderr)


def prepare(e):
    e.flow = Flow.decode(e.code,getattr(e,"graph",None))
    updates = kun_map25.prepare(e)
    enable = (e.kun_unit and e.b29 and not e.flow.tape and os.getenv("KUN_B29_EQUIV")!="off")
    trace = e.b29 and os.getenv("KUN_B29_EXPLAIN") == "1"
    plans = {}
    for r in e.flow.loops:
        ir = None
        reason = "unsupported body, edge, helper or resource budget"
        try:
            ir = decode(e,r,enable)
        except (ValueError, IndexError, Budget) as exc:
            reason = str(exc) or "unknown header"
        try:
            plan = select(e,r,ir,updates)
        except (IndexError, ValueError, Budget) as exc:
            reason = str(exc) or "unverified body"
            plan = None
        if trace:
            explain(r,ir,plan,reason)
        if plan:
            plans[r.head] = plan
            e.starts.update((r.head,r.exit))
    e.guarded_entries = {p.region.head for p in plans.values()
                         if p.kind=="scalar" and p.ir and p.ir.guarded}
    e.stats["equiv_loops"] = sum(bool(p.ir and p.ir.proof!="direct") for p in plans.values())
    e.stats["ir_loops"] = len(e.flow.loops)
    e.stats["ir_plans"] = len(plans)
    return plans, updates


def emit(e, plan):
    r, data = plan.region, plan.payload
    if plan.kind == "array":
        kun_arrays271.emit_loop(e,r.head,data)
    elif plan.kind == "count":
        kun_count271.emit_loop(e,r.head,data)
    elif plan.kind == "stream":
        import b29_stream
        b29_stream.emit_loop(e,r.head,data)
    elif plan.kind == "scalar":
        if e.b29:
            import b29_ssa
            if b29_ssa.emit_loop(e,r.head,r.stop,data):
                return
        e.loop(r.head,r.stop,data)
    else:
        raise AssertionError(plan.kind)
