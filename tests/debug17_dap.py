"""Drive the deployed stdio adapter using DAP frames, no editor dependency."""
import json
import subprocess
from pathlib import Path


def send(command, **arguments):
    global serial
    serial += 1
    raw = json.dumps(dict(seq=serial, command=command, type="request",
                          arguments=arguments), ensure_ascii=False).encode()
    proc.stdin.write(b"Content-Length: %d\r\n\r\n" % len(raw) + raw)
    proc.stdin.flush()
    return serial


def take_until(kind, value):
    while True:
        line = proc.stdout.readline()
        assert line.startswith(b"Content-Length:"), line
        size = int(line.split(b":")[1])
        assert proc.stdout.readline() == b"\r\n"
        msg = json.loads(proc.stdout.read(size))
        if msg.get("event") == "output":
            outputs.append(msg["body"]["output"])
        if msg.get(kind) == value:
            return msg
        assert msg.get("event") in ("continued", "output"), msg


def request(command, expected=True, **args):
    msg = take_until("request_seq", send(command, **args))
    assert msg["success"] == expected, msg
    return msg.get("body", {})


def stopped(reason, *lines):
    event = take_until("event", "stopped")
    assert event["body"]["reason"] == reason, event
    items = request("stackTrace", threadId=1)["stackFrames"]
    assert [f["line"] for f in items] == list(lines), items
    assert all(f["source"]["path"] == source for f in items), items


serial = 0
outputs = []
source = str(Path("examples/add.kun").resolve())
proc = subprocess.Popen(["bin/kun", "debug", "--dap"], stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE)
try:
    assert request("initialize", clientID="坤", adapterID="kun")["supportsConfigurationDoneRequest"]
    request("launch", program=source, cwd=str(Path.cwd()), stopOnEntry=True)
    take_until("event", "initialized")
    bp = request("setBreakpoints", source={"path": source},
                 breakpoints=[{"line": 4}, {"line": 7}])["breakpoints"]
    assert [x["verified"] for x in bp] == [False, True], bp
    request("configurationDone")
    stopped("entry", 6)
    request("stepIn", threadId=1)
    stopped("step", 2, 6)
    ref = request("scopes", frameId=1)["scopes"][0]["variablesReference"]
    pairs = request("variables", variablesReference=ref)["variables"]
    assert [(v["name"], v["value"]) for v in pairs] == [("a", "20"), ("b", "22")], pairs
    request("evaluate", expected=False, frameId=1, expression="a + b")
    request("stepOut", threadId=1)
    stopped("breakpoint", 7)
    assert request("evaluate", frameId=1, expression="answer")["result"] == "42"
    request("continue", threadId=1)
    assert take_until("event", "exited")["body"]["exitCode"] == 0
    take_until("event", "terminated")
    assert "".join(outputs) == "42\n", outputs
    for command, key in (("scopes", "scopes"), ("variables", "variables"),
                         ("stackTrace", "stackFrames"), ("breakpointLocations", "breakpoints")):
        assert request(command)[key] == []
    request("disconnect")
    assert proc.wait(timeout=3) == 0
finally:
    if proc.poll() is None:
        proc.kill()
        proc.wait()
print("PASS: Kun DAP stdio handshake, verified source stops, stepIn, stepOut, stack, scopes, evaluate and output.")

