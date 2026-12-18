#!/usr/bin/env python3
"""Command-line debugger and stdio Debug Adapter Protocol for Kun."""
import argparse
import json
import os
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dbg_core import DebugError, Session

COMMANDS = """Commands
  b [FILE:]LINE     set a line breakpoint, b alone lists breakpoints
  d [FILE:]LINE     delete a breakpoint, d all clears all breakpoints
  c                 continue to the next breakpoint
  s / n / finish    step into / over / out
  bt                show the call stack, innermost frame first
  frame N           select a frame (0 = current)
  locals / p NAME   inspect local variables and arguments
  list              show source around the selected line
  h / q             help / terminate"""
MODES = {"s": "stepIn", "step": "stepIn", "n": "next", "next": "next",
         "finish": "stepOut", "out": "stepOut", "c": "continue", "continue": "continue"}


def log(message):
    print(message, file=sys.stderr, flush=True)


def location(frame):
    return "%s:%d:%d in %s" % (frame.fn.path, frame.line, frame.col, frame.fn.name)


def breakpoint_at(session, spec):
    path, _, number = spec.rpartition(":")
    file = str(Path(path).resolve()) if path else str(session.source)
    if not number.isdecimal() or (file, int(number)) not in session.locations:
        raise DebugError("no executable statement at " + spec)
    return file, int(number)


def console(args):
    session = Session(args.source, os.getcwd(), args.checked, args.stdin, arguments=args.arguments)
    try:
        for spec in args.breakpoints:
            session.breakpoints.add(breakpoint_at(session, spec))
        mode = "continue" if args.run else "entry"
        while True:
            reason = session.advance(mode)
            if reason is None:
                status = session.finish()
                log("Exited with status %d" % status)
                return status
            selected = 0
            f = session.stack[-1]
            log("[%s] %s\n  %s" % (reason, location(f), f.text))
            while True:
                if sys.stdin.isatty():
                    print("(kun) ", end="", file=sys.stderr, flush=True)
                line = sys.stdin.readline()
                if not line:
                    return 0
                parts = line.strip().split(None, 1)
                if not parts:
                    continue
                cmd, arg = parts[0], parts[1] if len(parts) > 1 else ""
                if cmd in MODES:
                    mode = MODES[cmd]
                    break
                if cmd in ("q", "quit"):
                    return 0
                if cmd in ("b", "break", "d", "delete"):
                    if not arg:
                        for bp in sorted(session.breakpoints):
                            log("Breakpoint %s:%d" % bp)
                        continue
                    if cmd in ("d", "delete") and arg == "all":
                        session.breakpoints.clear()
                        continue
                    try:
                        bp = breakpoint_at(session, arg)
                    except DebugError as exc:
                        log(str(exc))
                        continue
                    if cmd in ("b", "break"):
                        session.breakpoints.add(bp)
                        log("Breakpoint set at %s:%d" % bp)
                    else:
                        session.breakpoints.discard(bp)
                        log("Breakpoint removed at %s:%d" % bp)
                elif cmd in ("bt", "backtrace"):
                    for index, frame in enumerate(reversed(session.stack)):
                        log("#%d %s" % (index, location(frame)))
                elif cmd in ("frame", "f"):
                    if arg.isdecimal() and int(arg) < len(session.stack):
                        selected = int(arg)
                        f = session.stack[-1 - selected]
                        log("#%d %s" % (selected, location(f)))
                    else:
                        log("Unknown frame")
                elif cmd in ("locals", "p", "print"):
                    only = arg if cmd != "locals" else None
                    items = list(session.variables(f, only))
                    if not items:
                        log("Unknown variable: " + arg if only else "(no visible locals)")
                    for name, typ, value in items:
                        log("%s = %s  (%s)" % (name, value, typ))
                elif cmd in ("l", "list"):
                    for i in range(max(1, f.line - 3), min(len(f.fn.rows), f.line + 3) + 1):
                        log("%s%5d  %s" % (">" if i == f.line else " ", i, f.fn.rows[i - 1]))
                else:
                    log(COMMANDS)
    finally:
        session.close()


def read_request():
    length = None
    while True:
        line = sys.stdin.buffer.readline(8193)
        if not line:
            return None
        if len(line) > 8192:
            raise DebugError("DAP header is too long")
        if not line.strip():
            break
        name, _, value = line.partition(b":")
        if name.lower() == b"content-length":
            length = int(value)
    if length is None or not 0 < length <= 8 * 1024 * 1024:
        raise DebugError("invalid DAP Content-Length")
    return json.loads(sys.stdin.buffer.read(length).decode("utf-8"))


class Adapter:
    """One process per launch. Serialize requests while the guest runs on a worker."""

    def __init__(self):
        self.seq = 0
        self.send_lock = threading.Lock()
        self.session = None
        self.running = False
        self.launched = False
        self.terminated = False
        self.closing = False
        self.stop_on_entry = False
        self.line_offset = self.col_offset = 0
        self.worker = None

    def send(self, obj):
        with self.send_lock:
            if self.closing:
                return
            self.seq += 1
            obj["seq"] = self.seq
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            sys.stdout.buffer.write(b"Content-Length: %d\r\n\r\n" % len(raw) + raw)
            sys.stdout.buffer.flush()

    def event(self, name, **body):
        self.send(dict(type="event", event=name, body=body))

    def output(self, category, text):
        self.event("output", category=category, output=text)

    def reply(self, req, body=None, error=None):
        response = dict(type="response", request_seq=req["seq"], command=req["command"],
                        success=error is None, body=body or {})
        if error is not None:
            response["message"] = error
        self.send(response)

    def drive(self, mode):
        session = self.session
        try:
            reason = session.advance(mode)
            if reason is not None:
                self.running = False
                self.event("stopped", reason=reason, threadId=1, allThreadsStopped=True)
                return
            status = session.finish()
        except (DebugError, OSError, EOFError, ValueError) as exc:
            self.output("stderr", "Kun debug: %s\n" % exc)
            status = 70
        self.terminated = True
        self.running = False
        session.close()
        self.event("exited", exitCode=status)
        self.event("terminated")

    def cleanup(self):
        self.closing = True
        if self.session:
            if self.session.proc and self.session.proc.poll() is None:
                self.session.proc.kill()
            if self.worker:
                self.worker.join(timeout=2)
            self.session.close()

    def get_frame(self, frame_id):
        if self.running or not self.session.paused:
            raise DebugError("program is not stopped")
        if not 1 <= frame_id <= len(self.session.stack):
            raise DebugError("unknown frame")
        return self.session.stack[-frame_id]

    def dispatch(self, req):
        args = req.get("arguments") or {}
        cmd = req["command"]
        s = self.session
        if cmd == "initialize":
            self.line_offset = 0 if args.get("linesStartAt1", True) else 1
            self.col_offset = 0 if args.get("columnsStartAt1", True) else 1
            if args.get("pathFormat", "path") != "path":
                raise DebugError("this adapter needs native filesystem paths")
            self.reply(req, dict(supportsConfigurationDoneRequest=True,
                                 supportsEvaluateForHovers=True,
                                 supportsTerminateRequest=True,
                                 supportsBreakpointLocationsRequest=True))
        elif cmd == "launch":
            if s:
                raise DebugError("already launched")
            cwd = Path(args.get("cwd") or os.getcwd()).resolve()
            if not args.get("program"):
                raise DebugError("launch requires a .kun program")
            self.session = Session(cwd / args["program"], cwd, args.get("checked", False),
                                   args.get("stdin"), self.output, args.get("args"))
            self.stop_on_entry = args.get("stopOnEntry", False)
            self.reply(req)
            self.event("initialized")
        elif cmd in ("disconnect", "terminate"):
            self.reply(req)
            if cmd == "terminate" and not self.terminated:
                self.event("terminated")
            return False
        elif cmd == "threads":
            self.reply(req, {"threads": [] if self.terminated else [{"id": 1, "name": "Kun"}]})
        elif cmd == "setExceptionBreakpoints":
            self.reply(req, {"breakpoints": []})
        elif self.terminated and cmd in ("scopes", "variables", "stackTrace", "breakpointLocations"):
            # An editor may already have queued these refreshes when the VM exits.
            # One empty reply also clears stale values in its variables panel.
            key = {"stackTrace": "stackFrames", "breakpointLocations": "breakpoints"}.get(cmd, cmd)
            self.reply(req, {key: []})
        elif not s or self.terminated:
            raise DebugError("no active launch")
        elif cmd in ("configurationDone", "stepIn", "stepOut", "continue", "next"):
            mode = cmd
            if cmd == "configurationDone":
                if self.launched:
                    raise DebugError("already configured")
                self.launched = True
                mode = "entry" if self.stop_on_entry else "continue"
            elif self.running or not s.paused:
                raise DebugError("program is not stopped")
            self.running = True
            self.reply(req, {"allThreadsContinued": True} if cmd == "continue" else {})
            if cmd != "configurationDone":
                self.event("continued", threadId=1, allThreadsContinued=True)
            self.worker = threading.Thread(target=self.drive, args=(mode,), daemon=True)
            self.worker.start()
        elif cmd == "pause":
            if not self.running:
                raise DebugError("program is not running")
            s.interrupt.set()
            self.reply(req)
        elif cmd in ("setBreakpoints", "breakpointLocations"):
            path = str((s.cwd / args["source"]["path"]).resolve())
            records = []
            if cmd == "breakpointLocations":
                start = args["line"]
                stop = args.get("endLine", start)
                for file, line in sorted(s.locations):
                    lineno = line - self.line_offset
                    if file == path and start <= lineno <= stop:
                        records.append(dict(line=lineno))
            else:
                updated = {b for b in s.breakpoints if b[0] != path}
                points = args.get("breakpoints")
                if points is None:
                    points = [{"line": n} for n in args.get("lines", [])]
                for bp in points:
                    key = (path, bp["line"] + self.line_offset)
                    record = dict(verified=False, line=bp["line"])
                    if key not in s.locations:
                        record["message"] = "No executable statement here"
                    elif any(bp.get(k) for k in ("condition", "hitCondition", "logMessage")):
                        record["message"] = "Only unconditional breakpoints are supported"
                    else:
                        record["verified"] = True
                        updated.add(key)
                    records.append(record)
                s.breakpoints = updated
            self.reply(req, {"breakpoints": records})
        elif cmd == "stackTrace":
            self.get_frame(1)
            frames = []
            start = args.get("startFrame", 0)
            end = start + (args.get("levels") or len(s.stack))
            for i, f in enumerate(reversed(s.stack)):
                if start <= i < end:
                    frames.append(dict(id=i + 1, name=f.fn.name,
                                       source=dict(name=Path(f.fn.path).name, path=f.fn.path),
                                       line=f.line - self.line_offset,
                                       column=f.utf16_col - self.col_offset))
            self.reply(req, {"stackFrames": frames, "totalFrames": len(s.stack)})
        elif cmd == "scopes":
            self.get_frame(args["frameId"])
            self.reply(req, {"scopes": [dict(name="Locals", variablesReference=args["frameId"],
                                             presentationHint="locals", expensive=False)]})
        elif cmd == "variables":
            f = self.get_frame(args["variablesReference"])
            values = [dict(name=k, type=t, value=v, evaluateName=k, variablesReference=0)
                      for k, t, v in s.variables(f)]
            self.reply(req, {"variables": values})
        elif cmd == "evaluate":
            f = self.get_frame(args.get("frameId", 1))
            item = next(s.variables(f, args["expression"].strip()), None)
            if not item:
                raise DebugError("enter a visible local name, not an expression")
            self.reply(req, dict(result=item[2], type=item[1], variablesReference=0))
        else:
            raise DebugError("unsupported request: " + cmd)
        return True

    def serve(self):
        try:
            while True:
                req = read_request()
                if req is None:
                    break
                if req.get("type") != "request":
                    continue
                try:
                    if not self.dispatch(req):
                        break
                except (DebugError, EOFError, OSError, ValueError, KeyError, TypeError) as exc:
                    self.reply(req, error=str(exc))
        finally:
            self.cleanup()
        return 0


def main():
    parser = argparse.ArgumentParser(prog="kun debug", description="Kun source debugger",
                                     formatter_class=argparse.RawDescriptionHelpFormatter,
                                     epilog=COMMANDS)
    parser.add_argument("source", nargs="?", help="entry .kun file")
    parser.add_argument("-b", "--break", action="append", default=[], dest="breakpoints",
                        metavar="[FILE:]LINE", help="set a breakpoint, repeatable")
    parser.add_argument("-c", "--continue", action="store_true", dest="run",
                        help="start running instead of stopping on entry")
    parser.add_argument("--checked", action="store_true", help="check unsigned overflow")
    parser.add_argument("--stdin", metavar="PATH", help="guest input (default EOF)")
    parser.add_argument("--dap", action="store_true", help="serve DAP over stdin/stdout")
    argv = sys.argv[1:]
    split = argv.index("--") if "--" in argv else len(argv)
    args = parser.parse_args(argv[:split])
    args.arguments = argv[split+1:]
    if args.dap:
        return Adapter().serve()
    if not args.source:
        parser.error("specify an entry .kun file or --dap")
    return console(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except (DebugError, EOFError, OSError, ValueError) as error:
        log("Kun debug: " + str(error))
        sys.exit(65)

