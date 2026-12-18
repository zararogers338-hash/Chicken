"""Kun debugger backend. Instrument a private copy of the linked CHV1 program.

The compiler owns the instruction stream, source coordinates and local layout.
All values (including caller frames) come from the running Chicken VM. The
debugger never evaluates guest code or reads process memory outside the VM.
"""
import fcntl
import json
import os
import re
import socket
import struct
import subprocess
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "bin"
ARRAYS = {"ints": "int", "uints": "uint", "floats": "float", "bools": "bool",
          "bytes": "byte", "strs": "string", "chs": "ch"}
MAX_CELLS = 4194304
WORD = struct.Struct("<Q")
INSN = struct.Struct("<BI")


class DebugError(Exception):
    pass


class Form(list):
    """One compiler-emitted HCL form, with the position of its open paren."""


def forms(data):
    stack = []
    line = col = 0
    for match in re.finditer(r'#[0-9]+:[0-9]+|[()]|"(?:\\.|[^"\\])*"|[^\s()]+', data):
        tok = match[0]
        if tok.startswith("#"):
            line, col = map(int, tok[1:].split(":"))
        elif tok == "(":
            node = Form()
            node.line, node.col = line, col
            stack.append(node)
        elif tok == ")":
            node = stack.pop()
            if stack:
                stack[-1].append(node)
            else:
                yield node
        elif stack:
            stack[-1].append(tok)


def type_of(expr, env, results, records):
    # Type hints for the renderer only. Unknown values are displayed as words.
    if isinstance(expr, str):
        if expr in env:
            return env[expr]
        if expr in ("true", "false"):
            return "bool"
        if expr.startswith('"'):
            return "string"
        if re.fullmatch(r"-?\d+[iu]?", expr):
            return "uint" if expr.endswith("u") else "int"
        if "." in expr:
            return "float"
        return "ch" if expr == "none" else "word"
    op = expr[0]
    if op in ("as", "new", "vnew"):
        return expr[1]
    if op == "call":
        return results.get(expr[1], "word")
    if op in ("=", "<", "or", "and", "not", "alive", "grow", "has", "teach", "link"):
        return "bool"
    if op == "len":
        return "int"
    if op in ("freeze", "concat"):
        return "string"
    if op in ("open", "create", "getb", "send", "close", "readn", "writen", "read"):
        return "uint"
    if op == "trait":
        return "int"
    if op in ("hen", "cock", "basket", "hatch"):
        return "ch"
    if op == "array":
        return next((arr for arr, t in ARRAYS.items() if t == expr[1]), "word")
    if op in ("field", "at", "resize", "+", "-", "*", "/", "%"):
        t = type_of(expr[1], env, results, records)
        if op == "at":
            return "byte" if t == "string" else ARRAYS.get(t, "word")
        if op == "field":
            return records.get(t, {}).get(expr[2], "word")
        return t
    return "word"


@dataclass
class Function:
    name: str
    path: str
    rows: list
    start: int
    records: dict
    params: int
    slots: list = field(default_factory=list)
    locations: dict = field(default_factory=dict)


def describe(hcl, path, offset):
    nodes = list(forms(hcl))
    rows = Path(path).read_text(encoding="utf-8").split("\n")
    records = {n[1]: {name: typ for typ, name in n[2:]} for n in nodes if n[0] == "struct"}
    results = {n[1]: n[-2] for n in nodes if
               (n[0] == "fn" and len(n) == 5)}
    results.update({n[1]: n[-1] for n in nodes if n[0] == "extern" and len(n) == 5})
    by_name = {}
    for n in nodes:
        if n[0] != "fn" or n.line // 1000000 != offset or re.match(r"__g\d+_", n[1]):
            continue  # Never offer stops in compiler helpers or injected stdlib.
        start = n.line % 1000000
        if not 1 <= start <= len(rows):
            continue
        display = n[1]
        if display.startswith("__g"):
            original = re.search(r"\bfn\s+(\w+)", rows[start - 1])
            if original:
                display = original[1] + "<…>"
        fn = Function(display, str(path), rows, start, records, len(n[2]))
        by_name[n[1]] = fn
        env = {}
        for typ, name in n[2]:
            env[name] = typ
            fn.slots.append((name, typ))
        pending = [(n[-1], {})]
        while pending:
            stmt, bindings = pending.pop()
            op = stmt[0]
            if op == "do":
                # The compiler lowers each match arm to a separate block,
                # assigning a unique slot to its payload variable.
                children = []
                for sub in stmt[1:]:
                    if sub[0] == "let" and isinstance(sub[1], str) and sub[1].startswith("__gb"):
                        row = rows[sub.line % 1000000 - 1].encode("utf-8")
                        token = re.match(rb"[A-Za-z_][A-Za-z0-9_]*", row[sub.col - 1:])
                        if token and token[0] != b"_":
                            bindings = {**bindings, sub[1]: token[0].decode("ascii")}
                    children.append((sub, bindings))
                pending.extend(reversed(children))
                continue
            if op in ("let", "letch"):
                if isinstance(stmt[1], Form):
                    typ, name = stmt[1]
                else:
                    name = stmt[1]
                    typ = type_of(stmt[2], env, results, records)
                env[name] = typ
                fn.slots.append((name, typ))
            if op in ("while", "if"):
                pending.extend((branch, bindings) for branch in reversed(stmt[2:]))
            # Generated match selectors implement a branch test, not its body.
            if op == "if" and "__gm" in str(stmt[1]):
                continue
            if op == "drop" and "__gm" in str(stmt[1]):
                continue
            if op == "let" and name.startswith("__gb"):
                continue
            fn.locations[stmt.line % 1000000, stmt.col] = bindings
    return by_name


@dataclass
class Event:
    kind: str
    fn: Function
    line: int = 0
    col: int = 0
    slot: int = 0


def source_map(feed, units, code):
    """Pair #@ positions with PCs, counting labels exactly as chicken-feed does."""
    pc = unit = 0
    marks = {}
    fn = None
    seen = set()
    writes = set()
    for row in feed.splitlines():
        row = row.strip()
        if row.startswith("#@ "):
            _, line, col, name = row.split()
            line, col = int(line), int(col)
            here = units[unit].get(name)
            if here is not fn:
                fn = here
                seen.clear()
                writes.clear()
                if fn:
                    marks.setdefault(pc, []).append(Event("enter", fn))
            elif fn and (line % 1000000, col) in fn.locations and line not in seen:
                seen.add(line)
                marks.setdefault(pc, []).append(Event("line", fn, line % 1000000, col))
            continue
        if not row or row.startswith(("#", "LABEL ")):
            continue
        if fn and row == "RET":
            marks.setdefault(pc, []).append(Event("leave", fn))
        if fn and row == "PUT" and pc >= 4:
            # HCL out_store emits LOAD fp, LIT slot, ADD, LOAD tmp, PUT.
            # Track real writes so an untaken branch cannot expose a stale cell.
            chunk = code[pc - 4:pc + 1]
            if ([a for a, b in chunk] == [17, 16, 21, 17, 20]
                    and chunk[0][1] == 0 and chunk[3][1] == 1):
                slot = chunk[1][1]
                if fn.params < slot <= len(fn.slots) and slot not in writes:
                    writes.add(slot)
                    marks.setdefault(pc + 1, []).append(Event("init", fn, slot=slot))
        pc += 1
        if unit + 1 < len(units) and pc == units[unit][None]:
            unit += 1
            fn = None
    if pc != len(code):
        raise DebugError("compiler source map does not match bytecode length")
    return marks


def compile_source(source, checked):
    if source.suffix != ".kun" or not source.is_file():
        raise DebugError("expected an existing .kun file: " + str(source))
    high = "kun-high-checked" if checked else "kun-high"

    def run(command, payload=None):
        p = subprocess.run(command, input=payload, cwd=ROOT, capture_output=True)
        if p.returncode:
            raise DebugError(str(source) + ": " + (p.stderr.decode("utf-8", "replace").strip()
                                                   or "compiler exited %d" % p.returncode))
        return p.stdout

    lowered = run([BIN / "kun-front"], source.read_bytes())
    if re.search(rb"^@(import|export) ", lowered, re.M):
        with tempfile.TemporaryDirectory(prefix="kun-graph-") as tmp:
            d = Path(tmp)
            (d / "kun.chh").write_bytes(lowered)
            run([ROOT / "libexec/kun-project", source, d, high, "trace"])
            binary = (d / "result").read_bytes()
            feed = (d / "core.feed").read_text(encoding="utf-8")
            modules = [(0, str(source))]
            for line in (d / "modules.list").read_text(encoding="utf-8").splitlines():
                offset, path = line.split("\t", 1)
                modules.append((int(offset), path))
            units = []
            end = 0
            for i, (offset, path) in enumerate(modules):
                hcl = (d / "graph" / ("%d.hcl" % i)).read_text(encoding="utf-8")
                unit = describe(hcl, path, offset)
                obj = (d / "graph" / ("%d.cho" % i)).read_bytes()
                end += struct.unpack_from("<I", obj, 4)[0]
                unit[None] = end
                units.append(unit)
    else:
        feed = run([BIN / high], lowered) + (ROOT / "view/aviary.feed").read_bytes()
        binary = run([BIN / "chickenc"], run([BIN / "chicken-feed"], feed))
        feed = feed.decode("utf-8") + "\nHALT 0\n"
        units = [describe(lowered.decode("utf-8"), source, 0)]
    if not binary.startswith(b"CHV1"):
        raise DebugError("unexpected compiler output")
    code = list(INSN.iter_unpack(binary[4:]))
    return code, source_map(feed, units, code)

def instrument(code, marks, fd):
    """Relocate linked code once. Every probe saves/restores the scratch cell.

    Protocol (one inherited AF_UNIX stream, independent of program I/O):
    VM sends u32 event ID; at a line also sends u32 fp and waits. A 1 byte
    followed by a big-endian u32 address reads a VM cell. A 0 resumes. Only
    the host can issue requests, and it exposes no arbitrary-address command.
    """
    events = []
    base = len(code) + 4 * sum(map(len, marks.values()))
    extra = []

    def op(num, arg=0):
        extra.append((num, arg))

    def send(addr, width):
        for i in range(width):
            op(16, fd)                 # LIT fd
            op(17, addr)               # LOAD value
            for _ in range(i // 3):
                op(16, 1 << 24)
                op(24)                 # DIV
            if i % 3:
                op(16, 1 << (8 * (i % 3)))
                op(24)
            op(16, 256)
            op(25)                     # MOD
            op(57)                     # FWRITE
            op(35)                     # DROP

    # Fast path for enter, leave and slot events: no round trip.
    notify = base
    op(18, 1)
    send(1, 4)
    op(31)
    suspend = base + len(extra)
    op(30, notify)
    send(0, 4)
    again = base + len(extra)
    op(40, fd)                         # FDREAD
    op(16, 1)
    op(26)                             # EQ 1
    exit_branch = len(extra)
    op(29)                             # JZ return
    op(40, fd)
    for _ in range(3):
        op(16, 256)
        op(23)                         # MUL
        op(40, fd)
        op(21)                         # ADD
    op(19)                             # GET
    op(18, 1)
    send(1, 8)
    op(28, again)
    extra[exit_branch] = 29, base + len(extra)
    op(31)
    if base + len(extra) > 262144:
        raise DebugError("debug probes exceed the 262144-instruction VM limit")
    offsets = []
    added = 0
    for pc in range(len(code)):
        offsets.append(pc + added)
        added += 4 * len(marks.get(pc, ()))
    result = bytearray(b"CHV1")
    for pc, (opcode, arg) in enumerate(code):
        for mark in marks.get(pc, ()):
            result += INSN.pack(17, 1)  # save scratch
            result += INSN.pack(16, len(events))
            result += INSN.pack(30, suspend if mark.kind == "line" else notify)
            result += INSN.pack(18, 1)  # restore scratch
            events.append(mark)
        if opcode in (28, 29, 30):
            arg = offsets[arg]
        result += INSN.pack(opcode, arg)
    for pair in extra:
        result += INSN.pack(*pair)
    return result, events


@dataclass
class Frame:
    fn: Function
    line: int
    col: int = 1
    fp: int = 0
    initialized: set = field(default_factory=set)

    @property
    def text(self):
        return self.fn.rows[self.line - 1].strip()

    @property
    def utf16_col(self):
        row = self.fn.rows[self.line - 1]
        prefix = row.encode("utf-8")[:self.col - 1].decode("utf-8", "ignore")
        return 1 + len(prefix.encode("utf-16-le")) // 2


def read_exact(sock, count):
    data = bytearray()
    while len(data) < count:
        part = sock.recv(count - len(data))
        if not part:
            raise EOFError()
        data += part
    return data


class Session:
    def __init__(self, source, cwd, checked=False, stdin=None, output=None, arguments=None):
        self.source = Path(source).resolve()
        self.cwd = Path(cwd).resolve()
        if arguments is None:
            arguments = []
        if not isinstance(arguments, list) or any(not isinstance(v, str) or "\0" in v for v in arguments):
            raise DebugError("launch args must be a list of strings without NUL")
        self.arguments = arguments
        self.stdin = (self.cwd / stdin).resolve() if stdin else None
        self.output = output
        self.breakpoints = set()
        self.locations = set()
        self.stack = []
        self.proc = None
        self.sock = None
        self.pumps = []
        self.paused = False
        self.interrupt = threading.Event()
        self.cells = {}
        self.code, self.marks = compile_source(self.source, checked)
        # ABI 4 wide Kun in the system debugger. Never expose the trailing
        # bitmap in the value preview or change the legacy core bounds.
        self.heap_end = 34078720 if len(self.code)>5 and self.code[5]==(16,1262895925) else MAX_CELLS
        for at_pc in self.marks.values():
            for ev in at_pc:
                if ev.kind == "line":
                    self.locations.add((ev.fn.path, ev.line))

    def _pump(self, pipe, category):
        import codecs
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        with pipe:
            while True:
                data = pipe.read1(8192)
                message = decoder.decode(data, final=not data)
                if message:
                    self.output(category, message)
                if not data:
                    break

    def start(self):
        # Keep ordinary file descriptor allocation stable for the guest.
        self.work = tempfile.TemporaryDirectory(prefix="kun-debug-")
        binary = Path(self.work.name) / "debug.cvm"
        self.sock, child = socket.socketpair()
        with child:
            fd = fcntl.fcntl(child, fcntl.F_DUPFD_CLOEXEC, 128)
            try:
                if fd > 1023:
                    raise DebugError("no free VM descriptor for the debugger")
                data, self.events = instrument(self.code, self.marks, fd)
                binary.write_bytes(data)
                pipe = subprocess.PIPE if self.output else None
                with open(self.stdin if self.stdin else os.devnull, "rb") as data_in:
                    self.proc = subprocess.Popen([ROOT / "seed/egg-system", "--debug", binary, *self.arguments], cwd=self.cwd,
                                                 pass_fds=(fd,), stdin=data_in, stdout=pipe,
                                                 stderr=pipe)
            finally:
                os.close(fd)
        if self.output:
            for kind in ("stdout", "stderr"):
                pump = threading.Thread(target=self._pump, args=(getattr(self.proc, kind), kind),
                                        daemon=True)
                self.pumps.append(pump)
                pump.start()

    def finish(self):
        status = self.proc.wait()
        for pump in self.pumps:
            pump.join()
        if self.sock is not None:
            self.sock.close()
        self.paused = False
        return status

    def close(self):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()
        if self.sock is not None:
            self.sock.close()
        if hasattr(self, "work"):
            self.work.cleanup()

    def advance(self, mode):
        """Advance the real VM to a line event. Return None at program exit."""
        if not self.proc:
            self.start()
        depth = len(self.stack)
        self.cells.clear()
        try:
            if self.paused:
                self.paused = False
                self.sock.sendall(b"\0")
            while True:
                event_id = int.from_bytes(read_exact(self.sock, 4), "little")
                if event_id >= len(self.events):
                    raise DebugError("invalid debugger event")
                ev = self.events[event_id]
                if ev.kind == "enter":
                    self.stack.append(Frame(ev.fn, ev.fn.start))
                    continue
                if not self.stack or self.stack[-1].fn is not ev.fn:
                    raise DebugError("debug frame and source map disagree")
                if ev.kind == "leave":
                    self.stack.pop()
                    continue
                frame = self.stack[-1]
                if ev.kind == "init":
                    frame.initialized.add(ev.slot)
                    continue
                frame.line, frame.col = ev.line, ev.col
                frame.fp = int.from_bytes(read_exact(self.sock, 4), "little")
                reason = None
                if (ev.fn.path, ev.line) in self.breakpoints:
                    reason = "breakpoint"
                elif self.interrupt.is_set():
                    reason = "pause"
                elif mode == "entry":
                    reason = "entry"
                elif (mode == "stepIn" or (mode == "next" and len(self.stack) <= depth)
                      or (mode == "stepOut" and len(self.stack) < depth)):
                    reason = "step"
                if reason:
                    self.interrupt.clear()
                    self.paused = True
                    return reason
                self.sock.sendall(b"\0")
        except EOFError:
            return None

    def cell(self, address):
        if not self.paused or not 0 <= address < self.heap_end:
            raise DebugError("invalid frame cell")
        if address not in self.cells:
            self.sock.sendall(b"\1" + address.to_bytes(4, "big"))
            self.cells[address] = int.from_bytes(read_exact(self.sock, 8), "little")
        return self.cells[address]

    def render(self, t, value, records, depth=0):
        if t == "int" and value >= 1 << 63:
            return str(value - (1 << 64))
        if t == "float":
            return repr(struct.unpack("<d", WORD.pack(value))[0])
        if t == "bool":
            return "true" if value else "false"
        if t == "ch":
            return "ch#%d" % value if value else "none"
        if t not in records and t not in ARRAYS and t != "string":
            return str(value)
        if not 524288 <= value < self.heap_end:
            return "<%s @%d>" % (t, value)
        size = self.cell(value)
        if size >= self.heap_end - value:
            return "<%s @%d>" % (t, value)
        if t == "string":
            data = bytes(self.cell(value + i + 1) & 255 for i in range(min(128, size)))
            return json.dumps(data.decode("utf-8", "replace"), ensure_ascii=False) + (
                "…" if size > 128 else "")
        if depth > 0:
            return "<%s @%d>" % (t, value)
        if t in ARRAYS:
            cells = [self.render(ARRAYS[t], self.cell(value + 1 + i), records, 1)
                     for i in range(min(size, 8))]
            return "[" + ", ".join(cells + (["…"] if size > 8 else [])) + "]"
        fields = records[t]
        if "__gsize" in fields:
            count = self.cell(value + 1 + list(fields).index("__gsize"))
            return ("Map" if "__gkeys" in fields else "List") + "(len=%d)" % count
        if "__gres" in fields or "__gopt" in fields:
            tag = self.cell(value + 1)
            if tag in (0, 1):
                case = (("Ok", "Err") if "__gres" in fields else ("Some", "None"))[tag]
                if case == "None":
                    return case
                return case + "(" + self.render(fields["__gv%d" % tag],
                                                self.cell(value + 2 + tag), records, 1) + ")"
        parts = [name + ": " + self.render(kind, self.cell(value + 1 + i), records, 1)
                 for i, (name, kind) in enumerate(list(fields.items())[:min(size, 8)])
                 if not name.startswith("__g")]
        if not parts:
            return "<%s @%d>" % (t, value)
        return "{" + ", ".join(parts + (["…"] if size > 8 else [])) + "}"

    def variables(self, frame, only=None):
        aliases = frame.fn.locations.get((frame.line, frame.col), {})
        for slot, (name, typ) in enumerate(frame.fn.slots, 1):
            name = aliases.get(name, name)
            if name.startswith("__g") or (only is not None and only != name):
                continue
            if slot > frame.fn.params and slot not in frame.initialized:
                continue
            value = self.cell(frame.fp + slot)
            yield name, typ, self.render(typ, value, frame.fn.records)

