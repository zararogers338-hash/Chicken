"""Kun 0.27 stdio language server. No nonstandard Python dependencies."""
import argparse
import json
import os
from pathlib import Path
import sys
import threading
import time
from urllib.parse import unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kun_checks import check, units


def read(stream):
    length = None
    while True:
        line = stream.readline(8193)
        if not line:
            raise EOFError
        if len(line) > 8192:
            raise ValueError("invalid LSP header")
        if line in (b"\r\n", b"\n"):
            break
        k, _, value = line.partition(b":")
        if k.lower() == b"content-length":
            length = int(value.strip())
    if length is None or not 0 < length <= 16 * 1024 * 1024:
        raise ValueError("invalid LSP frame length")
    data = stream.read(length)
    if len(data) != length:
        raise EOFError
    return json.loads(data)


def filename(uri):
    parsed = urlsplit(uri)
    if parsed.scheme != "file" or parsed.netloc not in ("", "localhost"):
        raise ValueError("Kun needs a local file URI")
    path = unquote(parsed.path)
    if not os.path.isabs(path) or any(c in path for c in "\0\n\r\t"):
        raise ValueError("invalid file URI")
    return os.path.normpath(path)


def offset(text, pos):
    line, col = pos["line"], pos["character"]
    if line < 0 or col < 0:
        raise ValueError("negative offset")
    start = 0
    for _ in range(line):
        start = text.index("\n", start) + 1
    current = text[start:].split("\n", 1)[0].rstrip("\r")
    return start + len(current.encode("utf-16-le")[:2*col].decode("utf-16-le"))


def apply_changes(text, changes):
    for change in changes:
        if "range" not in change:
            text = change["text"]
        else:
            where = change["range"]
            start, end = offset(text, where["start"]), offset(text, where["end"])
            if end < start:
                raise ValueError("invalid change range")
            text = text[:start] + change["text"] + text[end:]
    return text


def edits(text):
    from kun_fmt import format_source
    result = format_source(text)
    if text == result:
        return []
    end = {"line": text.count("\n"), "character": units(text.rsplit("\n", 1)[-1])}
    return [{"range": {"start": {"line": 0, "character": 0}, "end": end},
             "newText": result}]


class Server:
    def __init__(self):
        self.docs = {}
        self.pending = {}
        self.cv = threading.Condition()
        self.writing = threading.Lock()
        self.ready = self.closed = False
        self.revision = 0
        self.live = True
        self.worker = threading.Thread(target=self.diagnostics, daemon=True)

    def send(self, **params):
        data = json.dumps({"jsonrpc": "2.0", **params}, ensure_ascii=False,
                          separators=(",", ":")).encode("utf-8")
        with self.writing:
            sys.stdout.buffer.write(f"Content-Length: {len(data)}\r\n\r\n".encode() + data)
            sys.stdout.buffer.flush()

    def publish(self, uri, errors, version=None):
        params = {"uri": uri, "diagnostics": errors}
        if version is not None:
            params["version"] = version
        self.send(method="textDocument/publishDiagnostics", params=params)

    def diagnostics(self):
        while True:
            with self.cv:
                self.cv.wait_for(lambda: self.pending or self.closed)
                if self.closed:
                    return
                path = min(self.pending, key=self.pending.get)
                delay = self.pending[path] - time.monotonic()
                if delay > 0:
                    self.cv.wait(delay)
                    continue
                self.pending.pop(path)
                text, uri, version = self.docs[path]
                revision = self.revision
                documents = {p: d[0] for p, d in self.docs.items()}
            try:
                errors = check(text, path, documents)
            except Exception as error:
                print(f"Kun diagnostics: {error}", file=sys.stderr, flush=True)
                continue
            with self.cv:
                if not self.closed and revision == self.revision:
                    self.publish(uri, errors, version)

    def update(self, method, params):
        doc = params["textDocument"]
        path, version = filename(doc["uri"]), doc.get("version")
        with self.cv:
            if method == "didClose":
                self.docs.pop(path, None)
                self.pending.pop(path, None)
                self.publish(doc["uri"], [])
            elif method == "didOpen":
                self.docs[path] = doc["text"], doc["uri"], version
            else:
                text, uri, current = self.docs[path]
                if method == "didChange":
                    if current is not None and version is not None and version <= current:
                        return
                    text = apply_changes(text, params["contentChanges"])
                else:
                    text, version = params.get("text", text), current
                self.docs[path] = text, uri, version
            self.revision += 1
            if self.live:
                # Check the edited buffer first. A changed export can invalidate
                # callers even when their own document version has not changed.
                now = time.monotonic()
                for p in self.docs:
                    self.pending[p] = now + (0.22 if p == path else 0.6)
                self.cv.notify()

    def call(self, method, params):
        if method == "initialize":
            self.ready = True
            options = params.get("initializationOptions") or {}
            self.live = options.get("diagnostics", True)
            return {"serverInfo": {"name": "Kun", "version": "0.31.0"},
                    "capabilities": {
                        "positionEncoding": "utf-16",
                        "textDocumentSync": {"openClose": True, "change": 2,
                                             "save": {"includeText": False}},
                        "completionProvider": {"triggerCharacters": ["."]},
                        "hoverProvider": True, "definitionProvider": True,
                        "documentSymbolProvider": True, "documentFormattingProvider": True}}
        if method == "shutdown":
            self.stop()
            return None
        if method in ("initialized", "$/cancelRequest", "$/setTrace"):
            return None
        if not method.startswith("textDocument/"):
            raise NotImplementedError
        task = method.split("/", 1)[1]
        if task in ("didOpen", "didChange", "didSave", "didClose"):
            return self.update(task, params)
        path = filename(params["textDocument"]["uri"])
        text = self.docs[path][0] if path in self.docs else Path(path).read_bytes().decode()
        if task == "formatting":
            return edits(text)
        import kun_index
        if task == "documentSymbol":
            return kun_index.symbols(text, path)
        fun = {"completion": kun_index.complete, "hover": kun_index.hover,
               "definition": kun_index.definition}.get(task)
        if fun is None:
            raise NotImplementedError
        pos = params["position"]
        documents = {p: d[0] for p, d in self.docs.items()}
        return fun(text, path, pos["line"], pos["character"], documents)

    def stop(self):
        with self.cv:
            self.closed = True
            self.cv.notify_all()

    def run(self):
        self.worker.start()
        try:
            while True:
                try:
                    msg = read(sys.stdin.buffer)
                except EOFError:
                    return 0
                except json.JSONDecodeError:
                    self.send(id=None, error={"code": -32700, "message": "invalid JSON"})
                    continue
                if not isinstance(msg, dict) or not isinstance(msg.get("method"), str):
                    self.send(id=None, error={"code": -32600, "message": "invalid request"})
                    continue
                method = msg["method"]
                if method == "exit":
                    return int(not self.closed)
                try:
                    if self.closed or (not self.ready and method != "initialize"):
                        raise ValueError("server not initialized or already shut down")
                    result = self.call(method, msg.get("params") or {})
                    reply = {"result": result}
                except NotImplementedError:
                    reply = {"error": {"code": -32601, "message": "unsupported method"}}
                except (ValueError, OSError, KeyError, TypeError, IndexError) as e:
                    reply = {"error": {"code": -32602, "message": str(e)}}
                except Exception as e:
                    reply = {"error": {"code": -32603, "message": str(e)}}
                if "id" in msg:
                    self.send(id=msg["id"], **reply)
                elif "error" in reply and reply["error"]["code"] != -32601:
                    print(reply["error"]["message"], file=sys.stderr, flush=True)
        finally:
            self.stop()
            self.worker.join(timeout=1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Kun language server over stdio")
    parser.add_argument("--stdio", action="store_true", help="use standard I/O (default)")
    parser.parse_args()
    try:
        sys.exit(Server().run())
    except (BrokenPipeError, ValueError) as error:
        print(error, file=sys.stderr)
        sys.exit(1)
