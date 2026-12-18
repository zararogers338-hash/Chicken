"""Supervise a noninteractive Kun command for an editor on Linux or WSL.

The editor holds this process's input pipe open for the lifetime of the task.
Closing the pipe requests cancellation, including when the editor disappears.
"""
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import time

KUN = Path(__file__).resolve().parents[1] / "bin" / "kun"


def stop_group(proc):
    # Only the private session created below receives signals. Let the shell's
    # EXIT trap remove temporary outputs before escalating. WNOWAIT reserves
    # the group leader's PID until we finish signalling its descendants.
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        until = time.monotonic() + 0.7
        while time.monotonic() < until:
            if os.waitid(os.P_PID, proc.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT):
                break
            time.sleep(0.02)
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    proc.wait()


def main(args):
    if len(args) != 2 or args[0] not in ("run", "check") or not args[1].endswith(".kun"):
        print("usage: kun editor-process run|check SOURCE.kun", file=sys.stderr)
        return 64

    cancelled = False

    def cancel(sig, frame):
        nonlocal cancelled
        cancelled = True

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT):
        signal.signal(sig, cancel)
    control = select.poll()
    control.register(0, select.POLLIN)

    def disconnected(timeout):
        for _, event in control.poll(timeout):
            if event & (select.POLLHUP | select.POLLERR | select.POLLNVAL):
                return True
            if event & select.POLLIN and not os.read(0, 4096):
                return True
        return False

    if cancelled or disconnected(0):
        return 143
    try:
        # Inherit stdout and stderr directly, including arbitrary binary data.
        proc = subprocess.Popen([KUN, *args], stdin=subprocess.DEVNULL, start_new_session=True)
    except OSError as exc:
        print(f"kun editor-process: {exc}", file=sys.stderr)
        return 69
    try:
        while proc.poll() is None:
            if cancelled or disconnected(50):
                break
    finally:
        if proc.returncode is None:
            stop_group(proc)
    return proc.returncode if proc.returncode >= 0 else 128 - proc.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
