"""Conservative scalar replacement on *validated*, unlinked, typed Kun HCL.

Track local aliases, scalar and managed field reads and writes. Emit an empty candidate on fallback.
The driver must type-check a nonempty candidate again before using its Feed.
"""
from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field


SCALARS = {"int", "uint", "bool", "byte", "float"}
# A projected reference is an ordinary typed local. Its root survives future
# allocations, and a field update replaces exactly this one local reference.
MANAGED = {"string", "ints", "uints", "bools", "bytes", "floats", "strs"}
# Changing KFC allocation pressure can affect automatic collections, heap
# counters, handle reuse and weak references. Check the whole translation unit,
# including helper functions that could observe an earlier allocation.
OBSERVERS = set("""
    blocks cells arena peak swept cycles autos kfc gcstep
    hen cock basket hatch grow role alive trait has teach link edge live fault
    conf freed extern export lib
""".split())
LEX = re.compile(r'#[0-9]+:[0-9]+|[()]|"(?:\\.|[^"\\])*"|[^\s()"]+')
ID = re.compile(r"[a-z_][a-zA-Z_0-9]{0,23}")


@dataclass(slots=True)
class Node:
    start: int
    end: int
    coord: str
    word: str
    items: list[Node] = field(default_factory=list)

    @property
    def head(self):
        return self.items[0].word if self.items else ""


def parse(source):
    """Track source slices; do not decode, escape or duplicate expressions."""
    roots, groups, stack = [], [], []
    coord = "#0:0"
    previous = 0
    for m in LEX.finditer(source):
        if source[previous:m.start()].strip():
            raise ValueError
        previous = m.end()
        part = m.group()
        if part.startswith("#"):
            if not re.fullmatch("#[0-9]+:[0-9]+", part):
                raise ValueError
            coord = part
        elif part == ")":
            if not stack:
                raise ValueError
            stack.pop().end = m.end()
        else:
            group = part == "("
            node = Node(m.start(), m.end(), coord, "" if group else part)
            if stack:
                stack[-1].items.append(node)
            elif group:
                roots.append(node)
            else:
                raise ValueError
            if group:
                groups.append(node)
                stack.append(node)
    if stack or source[previous:].strip():
        raise ValueError
    return roots, groups


def shape(node):
    if node.head != "struct" or len(node.items) < 3:
        return {}
    fields = {}
    for decl in node.items[2:]:
        if len(decl.items) != 2:
            return {}
        dtype, name = (x.word for x in decl.items)
        if dtype not in SCALARS | MANAGED or not name or name in fields:
            return {}
        fields[name] = dtype
    return fields


def inside(root):
    pending = [root]
    while pending:
        item = pending.pop()
        yield item
        pending.extend(x for x in reversed(item.items) if x.items)


def local_name(binding, record):
    """Accept a plain binding or an explicit binding of this exact type."""
    if binding.word:
        name = binding
    elif len(binding.items) == 2 and binding.items[0].word == record:
        name = binding.items[1]
    else:
        return
    if (ID.fullmatch(name.word) and not name.word.startswith("__g")
            and name.word not in {"true", "false", "none"}):
        return name


def local_group(uses, decl, record, fields):
    """Follow immutable name copies to a fixed point.

    The typed front end has already checked unique locals and definite
    assignment across branches and loop backedges. Aliases share their
    field slots. Rebinding any name, passing or returning the complete
    record, or embedding it in another aggregate disqualifies the group.
    """
    first = local_name(decl.items[1], record)
    if first is None:
        return
    seen = {first.word}
    pending = [(first, decl)]
    reads, aliases, writes = [], [], []
    while pending:
        variable, definition = pending.pop()
        for node, i in uses.get(variable.word, ()):
            if node.items[i] is variable:
                continue
            if i == 2 and node.head in ("field", "put"):
                continue  # Field selector, not a use of a local of the same name.
            if node.start < definition.end:
                return
            if (node.head == "field" and i == 1 and len(node.items) == 3
                    and node.items[2].word in fields):
                reads.append(node)
            elif (node.head == "put" and i == 1 and len(node.items) == 4
                  and node.items[2].word in fields):
                writes.append(node)
            elif node.head == "let" and i == 2 and len(node.items) == 3:
                alias = local_name(node.items[1], record)
                if alias is None or alias.word in seen:
                    return
                seen.add(alias.word)
                aliases.append(node)
                pending.append((alias, node))
            else:
                # Includes whole-object reassignment, passing, returning,
                # capture by a closure and storing into another object.
                return
    return reads, aliases, writes


def split_declaration(decl, fields, names):
    """Rewrite only gaps around initializer subexpressions.

    Keeping argument source spans in place lets earlier field projections
    inside this constructor participate in the same pass. Preserve the
    order, declared types and original diagnostic coordinates, even when
    none of the resulting fields are read.
    """
    cursor = decl.start
    prefix = "(do"
    for (name, dtype), value in zip(fields.items(), decl.items[2].items[2:]):
        yield cursor, value.start, (
            f"{prefix}\n{decl.coord}\n(let ({dtype} {names[name]})\n{value.coord}\n"
        )
        prefix, cursor = ")", value.end
    yield cursor, decl.end, "\n))"


def scalarize(source, stats=None):
    # Avoid a second full HCL parse when the source has no candidate at all.
    if not source.startswith("(typed)") or not re.search(r"(?m)^#[1-9][0-9]{0,5}:\d+\nnew$", source):
        return "", (0, 0, 0)
    roots, groups = parse(source)
    if any(n.head in OBSERVERS for n in groups):
        return "", (0, 0, 0)
    structs = {}
    for n in roots:
        if (n.head == "struct" and len(n.items) > 2 and n.coord != "#0:0"
                and 0 < int(n.coord[1:].split(":")[0]) < 1000000):
            name = n.items[1].word
            fields = shape(n)
            if fields and ID.fullmatch(name) and not name.startswith("__g"):
                structs[name] = fields
    if not structs:
        return "", (0, 0, 0)
    taken = {t.word for n in groups for t in n.items if t.word}
    edits = []
    serial = records = slots = reads = 0
    alias_count = composed = dead = 0
    mutable = managed = extended = extra_slots = extra_aliases = extra_reads = stores = 0
    for fn in roots:
        if not (fn.head == "fn" and len(fn.items) >= 4
                and 0 < int(fn.coord[1:].split(":")[0]) < 1000000):
            continue
        # Names are function-local in HCL. Count every lexical use, including
        # uses in nested control flow. Unexpected positions conservatively
        # disqualify the entire alias group on a write or escape.
        uses = {}
        locals_used = len(fn.items[2].items)
        decls = []
        for n in inside(fn):
            for index, token in enumerate(n.items):
                if token.word:
                    uses.setdefault(token.word, []).append((n, index))
            if n.head in ("let", "letch"):
                locals_used += 1
            if n.head == "let" and len(n.items) == 3 and n.items[2].head == "new":
                decls.append(n)
        constructor_spans = []
        replaced_reads = []
        for decl in decls:
            init = decl.items[2]
            if len(init.items) < 3:
                continue
            record = init.items[1].word
            fields = structs.get(record)
            if not fields or len(fields) != len(init.items)-2:
                continue
            group = local_group(uses, decl, record, fields)
            if group is None:
                continue
            sites, aliases, writes = group
            delta = len(fields) - 1 - len(aliases)
            if locals_used + delta > 63:
                continue
            names = {}
            for name in fields:
                serial += 1
                while f"__ksr{serial}" in taken:
                    serial += 1
                names[name] = f"__ksr{serial}"
            edits.extend(split_declaration(decl, fields, names))
            for alias in aliases:
                edits.append((alias.start, alias.end, "(do)"))
            for site in sites:
                edits.append((site.start, site.end, names[site.items[2].word]))
            for site in writes:
                # Rewrite only the prefix so a projection on the right hand
                # side remains a disjoint edit. Retain its original location.
                value = site.items[3]
                local = names[site.items[2].word]
                edits.append((site.start, value.start,
                              f"(set {local}\n{value.coord}\n"))
            locals_used += delta
            has_refs = any(t in MANAGED for t in fields.values())
            if writes or has_refs:
                mutable += bool(writes)
                managed += has_refs
                extended += 1
                extra_slots += len(fields)
                extra_aliases += len(aliases)
                extra_reads += len(sites)
                stores += len(writes)
                continue
            # Keep the original read-only counters comparable across releases.
            constructor_spans.append((decl.start, decl.end))
            replaced_reads.extend(s.start for s in sites)
            records += 1
            slots += len(fields)
            reads += len(sites)
            alias_count += len(aliases)
            dead += not sites
        # These spans are ordered, nonoverlapping top-level initializers.
        pos = 0
        for offset in sorted(replaced_reads):
            while pos < len(constructor_spans) and constructor_spans[pos][1] <= offset:
                pos += 1
            if pos < len(constructor_spans) and constructor_spans[pos][0] <= offset:
                composed += 1
    if not edits:
        return "", (0, 0, 0)
    pieces = []
    previous = 0
    for start, end, replacement in sorted(edits):
        # Only disjoint edits can be applied without changing expression order.
        if start < previous:
            return "", (0, 0, 0)
        pieces.extend((source[previous:start], replacement))
        previous = end
    pieces.append(source[previous:])
    if stats is not None:
        stats.update(aliases=alias_count, composed=composed, dead=dead,
                     mutable_records=mutable, managed_records=managed,
                     extra_slots=extra_slots, extra_aliases=extra_aliases,
                     extra_reads=extra_reads, field_stores=stores,
                     removed_records=records+extended)
    return "".join(pieces), (records, slots, reads)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stats", action="store_true")
    args = parser.parse_args()
    stats = {}
    try:
        transformed, counts = scalarize(sys.stdin.buffer.read().decode("utf8"), stats)
    except (ValueError, IndexError, RecursionError):
        transformed, counts = "", (0, 0, 0)
    if args.stats:
        summary = "Kun SROA: records=%d fields=%d reads=%d" % counts
        print(summary, *(f"{k}={v}" for k,v in stats.items()), file=sys.stderr)
    if transformed:
        sys.stdout.buffer.write(transformed.encode("utf8"))


if __name__ == "__main__":
    main()
