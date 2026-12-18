"""Reuse proven equal values within one guarded integer loop iteration.

Only the analysis tree is expanded. Evaluating a candidate never rewrites
the original bytecode, a guard, the induction update or a local store.
"""
from dataclasses import dataclass
import os

from kun_ir import induction
from kun_equiv import Domain, Budget, MIN_INT, MAX_INT

SIGNED = {62: "+", 63: "-", 64: "*", 65: "/", 66: "%"}


@dataclass(frozen=True)
class Item:
    tree: tuple
    size: int
    key: tuple | None


def reduce(actions):
    if os.environ.get("KUN_B29_EQUIV") == "off":
        return
    facts = induction(actions)
    if not facts:
        return
    counter,limit = facts
    # This box holds on the optimized path only: Emitter.loop checks the
    # original start for nonnegativity and executes only while i < limit.
    domain = Domain({})
    slots = {}
    identities = set()
    stack = []
    out = actions[:4]

    def analyze(tree, size):
        # Limit expansion of previous definitions and DUP in the proof tree.
        if size > 96:
            raise Budget()
        value = domain.analyze(tree)
        if value.safe:
            identities.add(value.key)
        return Item(tree, size, value.key if value.safe else None)

    def name(label, box=(MIN_INT, MAX_INT)):
        domain.ranges[label] = box
        return analyze(("var",label),1)

    try:
        for pos,(kind,arg) in enumerate(actions[4:-4]):
            start = len(out)
            if kind == "read":
                if arg not in slots:
                    box = (0,limit-1) if arg == counter else (MIN_INT, MAX_INT)
                    slots[arg] = name(f"s{arg}",box)
                item = slots[arg]
            elif kind == "imm":
                if not 0 <= arg < 1 << 64:
                    return
                value = arg if arg <= MAX_INT else arg-(1<<64)
                item = analyze(("num",value),1)
            elif kind == "dup":
                item,_ = stack[-1]
            elif kind == "write":
                if len(stack)!=1:
                    return
                item,_ = stack.pop()
                # A stored checked result is an arbitrary valid int on every
                # path that got here. Do not repeat a risky tree in a proof.
                slots[arg] = item if item.key is not None else name(f"v{pos}")
                out.append((kind,arg))
                continue
            elif kind == "math" and arg in SIGNED:
                right,_ = stack.pop()
                left,start = stack.pop()
                tree = (SIGNED[arg],left.tree,right.tree)
                item = analyze(tree, 1+left.size+right.size)
                if item.key is not None:
                    if stack and stack[-1][0].key == item.key:
                        kind,arg = "dup",0
                    else:
                        slot = next((s for s,v in slots.items() if v.key == item.key),None)
                        if slot is not None:
                            kind,arg = "read",slot
                    if kind != "math":
                        # This is an already-proven total pure subtree. Its
                        # value is available in a still-live definition.
                        del out[start:]
            else:
                return
            out.append((kind,arg))
            stack.append((item,start))
    except (Budget,IndexError):
        return
    if stack:
        return
    out += actions[-4:]
    saved = sum(k=="math" for k,_ in actions)-sum(k=="math" for k,_ in out)
    if saved > 0:
        return out,len(identities),saved
