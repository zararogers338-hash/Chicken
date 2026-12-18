"""Exercise the real VS Code process supervisor and installed Kun driver."""
import os
from pathlib import Path
import select
import signal
import subprocess as sp
import tempfile
import time

KUN = Path(__file__).resolve().parents[1] / "bin" / "kun"


def editor(action, path):
    return sp.Popen([KUN, "editor-process", action, path], cwd=path.parent,
                    stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE)


def compare(action, path):
    normal = sp.run([KUN, action, path], cwd=path.parent, stdin=sp.DEVNULL,
                    stdout=sp.PIPE, stderr=sp.PIPE, timeout=15)
    with editor(action, path) as proc:
        try:
            # Keep the editor's pipe open until the noninteractive child exits.
            assert proc.wait(timeout=15) == normal.returncode
            assert proc.communicate(timeout=2) == (normal.stdout, normal.stderr)
        finally:
            if proc.poll() is None:
                proc.terminate()


def cancel(path, sig):
    with editor("run", path) as proc:
        group = None
        try:
            assert select.select([proc.stdout], [], [], 15)[0], "program never started"
            assert proc.stdout.readline() == b"ready\n", "loop did not begin"
            children = Path(f"/proc/{proc.pid}/task/{proc.pid}/children").read_text().split()
            assert len(children) == 1
            leader = int(children[0])
            assert os.getpgid(leader) == leader and leader != os.getpgrp()
            group = leader
            if sig is None:
                proc.stdin.close()
            else:
                proc.send_signal(sig)
            assert proc.wait(timeout=3) != 0, "expected cancelled status"
            deadline = time.monotonic() + 1
            while time.monotonic() < deadline:
                try:
                    os.killpg(group, 0)
                except ProcessLookupError:
                    group = None
                    break
                time.sleep(0.02)
            assert group is None, "Kun task left a process running"
        finally:
            if group is not None:
                try:
                    os.killpg(group, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            if proc.poll() is None:
                proc.terminate()


with tempfile.TemporaryDirectory() as folder:
    source = Path(folder, "watch 鸡.kun")
    source.write_text('fn main() { println("游隼"); println(read()); exit(7) }', encoding="utf-8")
    compare("run", source)
    compare("check", source)
    source.write_text("fn main() { let x = }", encoding="utf-8")
    compare("check", source)
    source.write_text('fn main() { println("ready"); while true { } }', encoding="utf-8")
    for request in (None, signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        cancel(source, request)
    assert sp.run([KUN, "editor-process", "run", source], stdin=sp.DEVNULL,
                  timeout=2).returncode == 143

print("PASS: noninteractive Kun editor tasks forward output/status and stop their entire process group.")
