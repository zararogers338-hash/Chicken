"""B-29 local integer SSA and value numbering for guarded CHN3 loops.

Each local at body entry has a fresh definition. Subsequent writes rename
that slot; only *currently available* names and the live stack top may be
used to replace computations. At a back edge the mapping is discarded.
"""
from __future__ import annotations
import os
from kun_ir import induction
import b29_types

# Opcode identity is part of the key. In particular a checked signed add
# cannot be replaced by its wrapping unsigned counterpart or vice versa.
INTEGER = frozenset((21, 22, 23, 24, 25, 26, 27, 61, 62, 63, 64, 65, 66, 67))
COMMUTE = frozenset((21, 23, 26, 61, 62, 64))


class Plan(list):
    """Carry tentative counters until the dispatcher verifies incoming edges."""

    def __init__(self, actions, values, reused):
        super().__init__(actions)
        self.values = values
        self.reused = reused
        self.value_saved = 0
        self.types = None
        self.egraph = {}


def _reference_number(actions):
    """Rebuild the original postfix body, folding pure repeated subtrees.

    The first evaluation is always retained, even for expressions capable
    of trapping. No store ever moves and no expression is speculated.
    """
    boundary = actions.index(("exit", 0)) + 1
    out = actions[:boundary]
    defs = {}       # instruction with SSA inputs -> canonical value number
    names = {}      # frame slot -> current SSA value
    stack = []      # (number, start of generating expression in out)

    def intern(key):
        return defs.setdefault(key, len(defs))

    for kind, arg in actions[boundary:]:
        start = len(out)
        if kind == "read":
            if arg not in names:
                names[arg] = intern(("entry", arg))
            value = names[arg]
        elif kind == "imm":
            value = intern((kind, arg))
        elif kind == "dup":
            value = stack[-1][0]
        elif kind == "write":
            # Interleaved assignments inside a larger expression would
            # defeat the contiguous-subtree test. Do not rewrite them.
            if len(stack) != 1:
                return None
            names[arg] = stack.pop()[0]
            out.append((kind, arg))
            continue
        elif kind == "math" and arg in INTEGER:
            right, _ = stack.pop()
            left, start = stack.pop()
            if arg in COMMUTE and left > right:
                left, right = right, left
            value = intern((kind, arg, left, right))
            if stack and stack[-1][0] == value:
                kind, arg = "dup", 0
            else:
                slot = next((n for n, v in names.items() if v == value), None)
                if slot is not None:
                    kind, arg = "read", slot
            if kind != "math":
                del out[start:]
        else:
            # Includes all floating operations and conversions.
            return None
        out.append((kind, arg))
        stack.append((value, start))
    if len(out) == len(actions) or stack:
        return None
    # A larger subtree may subsume an earlier substitution. Count the
    # actual number of saved operations, not intermediate rewrites.
    reused = sum(k == "math" for k, _ in actions) - sum(k == "math" for k, _ in out)
    return Plan(out, len(defs), reused)


def number(actions):
    reply=b29_types._native(0,actions)
    if reply is None:return _reference_number(actions)
    return Plan(*reply[0]) if reply[0] else None


def reuse(actions):
    """Preserve the structural pass if the stronger proof adds nothing."""
    import b29_value
    return _choose(actions,number(actions),b29_value.reduce(actions))


def _choose(actions,exact,improved):
    # Never let value numbering turn the checked induction step into a copy.
    # Both the register-pressure pass and late emission use this filter.
    facts = induction(actions)
    if exact and facts and induction(exact) != facts:
        exact = None
    if improved is None:
        return exact
    plan = Plan(*improved)
    if facts and induction(plan) != facts:
        return exact
    plan.value_saved = plan.reused - (exact.reused if exact else 0)
    return plan if plan.value_saved > 0 else exact


def candidate(actions):
    """Constrain type propagation to the body of the same guarded loop."""
    if os.environ.get("KUN_B29_TYPES") == "off":
        return reuse(actions)
    # Algebraic equivalence is a separate pass. Send its candidate along
    # with the unmodified input, so the Kun worker needs one round trip.
    import b29_value
    alternate=b29_value.reduce(actions)
    reply=b29_types._native(2,actions,alternate)
    if reply is None:
        plan=_choose(actions,_reference_number(actions),alternate)
        summary=b29_types._reference_analyze(plan if plan is not None else actions)
    else:
        exact,selected,summary=reply
        plan=Plan(*exact) if exact else None
        if selected==2:
            plan=Plan(*alternate)
            plan.value_saved=plan.reused-(exact[2] if exact else 0)
    if summary is None or induction(summary.actions) != induction(actions):
        return plan
    if summary.folds or summary.copies or summary.constants:
        result = Plan(summary.actions, summary.values, plan.reused if plan else 0)
        if plan is not None:
            result.value_saved = plan.value_saved
        plan = result
    # Saturate only after typed SSA has retained all observable writes.
    # Neither the original induction proof nor the stack guard may change.
    import b29_egraph
    old = plan if plan is not None else actions
    reduced = b29_egraph.reduce(old)
    if reduced:
        optimized,stats=reduced
        result = Plan(optimized,summary.values,plan.reused if plan else 0)
        if plan:
            result.value_saved=plan.value_saved
        result.egraph=stats
        plan=result
    if plan is not None:
        plan.types = summary
    return plan


def compress(actions, live, budget, stats):
    """Try to fit a previously unpromotable loop in the host register set.

    Only register pressure can shrink. The caller keeps its original VM
    stack guard, derived from the complete unoptimized instruction range.
    """
    if budget < 2:
        return actions, live
    plan = candidate(actions)
    if plan is None:
        return actions, live
    level = peak = 0
    for kind, _ in plan:
        if kind in ("read", "imm", "dup"):
            level += 1
        elif kind in ("math", "write", "exit"):
            level -= 1
        peak = max(peak, level)
    return (plan, peak) if peak <= budget else (actions, live)


def emit_loop(emitter, start, stop, pattern):
    regs, actions, peak, fence = pattern
    plan = actions if isinstance(actions, Plan) else candidate(actions)
    if plan is None:
        return False
    if plan.value_saved:
        # Verify the extracted plan still has the guarded original induction.
        if not emitter.induction(plan) or emitter.induction(plan) != emitter.induction(actions):
            raise ValueError("B-29 induction guard mismatch")
        emitter.stats["value_loops"] += 1
        emitter.stats["value_saved"] += plan.value_saved
    emitter.loop(start, stop, (regs, plan, peak, fence))
    if plan.types is not None:
        emitter.stats["typed_loops"] += 1
        emitter.stats["ssa_phi"] += len(plan.types.phis)
        emitter.stats["typed_folds"] += plan.types.folds
        emitter.stats["typed_copies"] += plan.types.copies
        emitter.stats["typed_constants"] += plan.types.constants
    emitter.stats.update(plan.egraph)
    emitter.stats["ssa_loops"] += 1
    emitter.stats["ssa_values"] += plan.values
    emitter.stats["ssa_reused"] += plan.reused
    return True
