"""End-to-end, dependency-free test of the installed language server."""
from pathlib import Path
import json
import os
import signal
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
signal.alarm(55)

def send(method, params, serial=None):
    payload = dict(jsonrpc="2.0", method=method, params=params)
    if serial is not None:
        payload["id"] = serial
    frame = json.dumps(payload, ensure_ascii=False).encode()
    head = b"Content-Length: %d\r\nContent-Type: application/vscode-jsonrpc; charset=utf-8\r\n\r\n" % len(frame)
    proc.stdin.write(head+frame)
    proc.stdin.flush()


def receive():
    first = proc.stdout.readline()
    assert first.startswith(b"Content-Length: "), first
    n = int(first.split(b":")[1])
    assert proc.stdout.readline() == b"\r\n"
    result = json.loads(proc.stdout.read(n))
    assert result["jsonrpc"] == "2.0"
    return result


def call(method, **params):
    send(method, params, 12)
    while True:
        reply = receive()
        if "id" in reply:
            assert reply["id"] == 12 and "result" in reply, reply
            return reply["result"]
        notes.append(reply["params"])


def diagnostics(uri, version):
    while True:
        event = notes.pop(0) if notes else receive()["params"]
        if event["uri"] == uri and event.get("version") == version:
            return event["diagnostics"]


def cursor(line, char):
    return {"line": line, "character": char}


def change(version, text, span=None):
    edit = {"text": text}
    if span:
        edit["range"] = span
    send("textDocument/didChange", {"textDocument": dict(uri=uri, version=version), "contentChanges": [edit]})


with tempfile.TemporaryDirectory() as f:
    folder = Path(f) / "坤 源码"
    folder.mkdir()
    path = folder / "main.kun"
    uri = path.as_uri()
    doc = {"uri": uri}
    notes = []
    proc = subprocess.Popen([ROOT/"bin/kun", "lsp", "--stdio"], cwd=folder,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        caps = call("initialize", rootUri=folder.as_uri(), capabilities={})["capabilities"]
        assert caps["positionEncoding"] == "utf-16"
        assert caps["documentFormattingProvider"] and caps["definitionProvider"]
        send("initialized", {})
        broken = 'fn main() { println("鸡🐔"); println(absent) }\r\n'
        send("textDocument/didOpen", {"textDocument": dict(doc,version=1,languageId="kun",text=broken)})
        error, = diagnostics(uri, 1)
        start = len(broken.split("absent")[0].encode("utf-16-le"))//2
        span = dict(start=cursor(0,start), end=cursor(0,start+6))
        assert error["code"] == "E0101" and error["range"] == span, error
        change(2,"42",span)
        assert not diagnostics(uri,2)
        change(3,'import std.string\nfn main(){\nlet x=string.try_int("42")\n}\n')
        where = cursor(2,len("let x=string.try_"))
        items = call("textDocument/completion",textDocument=doc,position=where)
        assert "try_int" in {i["label"] for i in items}
        assert "try_int" in call("textDocument/hover",textDocument=doc,position=where)["contents"]["value"]
        assert call("textDocument/definition",textDocument=doc,position=where)["uri"].endswith(".kun")
        assert "main" in {s["name"] for s in call("textDocument/documentSymbol",textDocument=doc)}
        formatted, = call("textDocument/formatting",textDocument=doc,options={"tabSize":4,"insertSpaces":True})
        assert "fn main() {" in formatted["newText"]
        assert not diagnostics(uri,3)
        helper = folder/"helper.kun"
        helper.write_text("pub fn old() -> int { return 0 }\n", encoding="utf-8")
        send("textDocument/didOpen", {"textDocument": dict(uri=helper.as_uri(),version=1,
            languageId="kun",text="pub fn live() -> int { return 1 }\n")})
        change(4, "/* A */ import /* B */ local./* C */helper\nfn main(){ println(helper.live()) }\n")
        assert not diagnostics(uri,4)
        assert call("textDocument/definition",textDocument=doc,position=cursor(1,27))["uri"] == helper.as_uri()
        send("textDocument/didClose",{"textDocument":{"uri":helper.as_uri()}})
        assert diagnostics(uri,4)[0]["code"] == "E0703"
        change(5,"fn main() { undefined }")
        change(6,"fn main() { println(42) }\n")
        assert not diagnostics(uri,6)
        change(7, "fn main() {\nlet u = float.bits(1.0)\nlet x = float.from_bits(u)\n}\n")
        assert not diagnostics(uri,7)
        for row, name, signature in [(1, "bits", "float.bits(x: float) -> uint"),
                                     (2, "from_bits", "float.from_bits(bits: uint) -> float")]:
            where = cursor(row, len("let x = float.") + 1)
            options = call("textDocument/completion", textDocument=doc, position=where)
            assert name in {item["label"] for item in options}, options
            detail = call("textDocument/hover", textDocument=doc, position=where)["contents"]["value"]
            assert signature in detail, detail
        change(8, "import local.helper as float\nfn main(){ println(float.old()) }\n")
        assert not diagnostics(uri,8)
        options = call("textDocument/completion", textDocument=doc,
                       position=cursor(1,len("fn main(){ println(float.")))
        assert {item["label"] for item in options} == {"old"}
        assert not path.exists() and "old()" in helper.read_text()
        send("textDocument/didClose",{"textDocument":doc})
        assert not diagnostics(uri,None)
        assert call("shutdown") is None
        send("exit",{})
        assert proc.wait(timeout=5)==0
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    assert list(folder.iterdir()) == [helper]
print("PASS: LSP UTF-16 edits, diagnostics, completion, definition, hover, outline, formatting and unsaved modules.")
