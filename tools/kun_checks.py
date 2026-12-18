"""Diagnostics for unsaved Kun buffers. Compile snapshots, never run user code."""
from pathlib import Path
import os
import re
import signal
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
from kun_index import Unit
LOCATION = re.compile(r"^(.+?):(\d+):(\d+): (?:Kun |Chicken )?(?:(E\d+): )?(.+)$")
MAX_FILE = 131072


def units(s):
    return len(s.encode("utf-16-le")) // 2


def diagnostic(text, line, col, message, code=None):
    lines = text.split("\n")
    row = max(0, min(line - 1, len(lines) - 1))
    value = lines[row].rstrip("\r")
    # Compiler positions count UTF-8 bytes, clients use UTF-16 code units.
    before = value.encode("utf-8")[:max(0, col - 1)].decode("utf-8", "ignore")
    at = units(before)
    rest = value[len(before):]
    match = re.match(r"[a-zA-Z_]\w*", rest, re.ASCII)
    end = at + units(match.group() if match else rest[:1])
    d = {"range": {"start": {"line": row, "character": at},
                   "end": {"line": row, "character": end}},
         "severity": 1, "source": "Kun", "message": message}
    if code:
        d["code"] = code
    return [d]


def _regular(base, path):
    """Refuse symlinks inside the project, including parent components."""
    if not path.is_relative_to(base):
        return False
    p = base
    for part in path.relative_to(base).parts:
        p = p / part
        if p.is_symlink():
            return False
    return True


def _read(path):
    if not path.is_file() or path.stat().st_size > MAX_FILE:
        return None
    return path.read_bytes()


def _mirror(tmp, entry, text, documents):
    project = next((p for p in entry.parents if any((p / name).is_file()
                    for name in ("Egg.toml", "Eggfile"))), None)
    base = project or entry.parent
    src = base / "src" if project else base
    seen = set()
    written = set()
    env = {k: v for k, v in os.environ.items() if not k.startswith("EGG_")}
    env["TMPDIR"] = str(tmp)
    if project:
        # This tells the regular driver to use the existing dependency tree,
        # bypassing automatic installation, package fetching and cache writes.
        env["EGG_DRIVER_ROOT"] = str(tmp)
        (tmp / "src").mkdir()
    def copy_manifest(owner):
        if owner in written:
            return
        written.add(owner)
        for name in ("Eggfile", "Egg.toml"):
            path = owner / name
            if _regular(base, path):
                data = _read(path)
                if data is not None:
                    dest = tmp / path.relative_to(base)
                    dest.parent.mkdir(exist_ok=True, parents=True)
                    dest.write_bytes(data)

    if project:
        copy_manifest(project)
    pending = [(entry, src)]
    total = 0
    while pending:
        file, module_root = pending.pop()
        if file in seen or not _regular(base, file):
            continue
        seen.add(file)
        if len(seen) > 256:
            raise ValueError("Too many imported files for editor diagnostics")
        data = text if file == entry else documents.get(str(file))
        if data is None:
            raw = _read(file)
            if raw is None:
                continue
            data = raw.decode("utf-8", "replace")
        else:
            raw = data.encode("utf-8")
        total += len(raw)
        if total > 16 * MAX_FILE:
            raise ValueError("Project too large for editor diagnostics")
        dest = tmp / file.relative_to(base)
        dest.parent.mkdir(exist_ok=True, parents=True)
        dest.write_bytes(raw)
        for parts, _ in Unit(data, file).imports.values():
            if parts[0] == "std":
                continue
            if parts[0] == "local":
                parts = parts[1:]
            elif project and len(parts) == 1:
                deps = project / ".egg" / "deps"
                if _regular(project, deps) and deps.is_dir():
                    for dep in deps.iterdir():
                        if (dep.name.replace("-", "_") == parts[0] and
                                _regular(project, dep) and dep.is_dir()):
                            copy_manifest(dep)
                            pending.append((dep / "src/lib.kun", dep / "src"))
            if parts:
                pending.append((module_root.joinpath(*parts).with_suffix(".kun"), module_root))
    return tmp / entry.relative_to(base), base, env


def check(text, path, documents):
    entry = Path(path)
    if not path.endswith(".kun"):
        return []
    if len(text) > MAX_FILE:
        return diagnostic(text, 1, 1, "Source too large for live checking")
    try:
        with tempfile.TemporaryDirectory(prefix="kun-check-") as folder:
            tmp = Path(folder)
            target, base, env = _mirror(tmp, entry, text, documents)
            with subprocess.Popen([ROOT / "bin/kun", "check", target],
                                  cwd=tmp, env=env, stdin=subprocess.DEVNULL,
                                  stderr=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                  start_new_session=True) as proc:
                try:
                    _, raw = proc.communicate(timeout=20)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.communicate()
                    return diagnostic(text, 1, 1, "Compiler check timed out")
                if proc.returncode == 0:
                    return []
                log = raw.decode("utf-8", "replace").splitlines()
            for line in log:
                m = LOCATION.match(line)
                if not m:
                    continue
                fname, row, col, code, msg = m.groups()
                if fname == str(target):
                    return diagnostic(text, int(row), int(col), msg, code)
                # Do not underline an unrelated token in the entry file.
                fname = fname.replace(str(tmp), str(base))
                return diagnostic(text, 1, 1, f"{fname}:{row}:{col}: {msg}", code)
            msg = log[0] if log else f"Compiler failed with status {proc.returncode}"
            return diagnostic(text, 1, 1, msg.replace(str(tmp), str(base))[:1024])
    except (OSError, ValueError) as error:
        return diagnostic(text, 1, 1, str(error))
