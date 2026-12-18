"""Cache only the compiler product of a self-contained Kun entry.

The program still runs on every invocation. Only the compilation path is
short-circuited; project and Egg graph resolution remain in the main driver.
"""

import hashlib
import os
import stat
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHICKEN = ROOT + "/bin/chicken"
VM = ROOT + "/seed/egg-system"
ARGS = sys.argv[1:]
MAX_SOURCE = 131072
MAX_CVM = 4 + 262144 * 5


def log(message):
    if os.environ.get("KUN_CACHE_LOG") == "1":
        print("Kun cache: " + message, file=sys.stderr, flush=True)


def bypass():
    log("BYPASS")
    os.execv(CHICKEN, [CHICKEN, "run", *ARGS])


def parse():
    options = set()
    i = 0
    while i < len(ARGS) and ARGS[i] in ("--checked", "-O", "--opt"):
        options.add("--checked" if ARGS[i] == "--checked" else "-O")
        i += 1
    if i >= len(ARGS) or not ARGS[i].endswith(".kun"):
        bypass()
    if i + 1 < len(ARGS) and ARGS[i + 1] != "--":
        bypass()
    return sorted(options), ARGS[i], ARGS[i + 2 :]


def private_dir():
    base = os.environ.get("KUN_CACHE_DIR")
    if not base:
        home = os.environ.get("XDG_CACHE_HOME")
        if not home and os.environ.get("HOME"):
            home = os.path.join(os.environ["HOME"], ".cache")
        if not home:
            bypass()
        base = os.path.join(home, "kun")
    if not os.path.isabs(base) or "\n" in base or "\r" in base:
        bypass()
    # No symlinks or untrusted writable ancestors. /tmp with a sticky bit is
    # allowed for isolated caches, and no existing directory's mode is changed.
    cache = os.path.join(os.path.normpath(base), "run-v1")
    here = "/"
    uid = os.geteuid()
    for component in cache.split("/"):
        if not component:
            continue
        here = os.path.join(here, component)
        try:
            item = os.lstat(here)
        except FileNotFoundError:
            try:
                os.mkdir(here, 0o700)
            except FileExistsError:
                pass
            item = os.lstat(here)
        if not stat.S_ISDIR(item.st_mode) or item.st_uid not in (0, uid):
            bypass()
        if item.st_mode & 0o022 and not item.st_mode & stat.S_ISVTX:
            bypass()
    if item.st_uid != uid or item.st_mode & 0o077:
        bypass()
    return here


def source_bytes(entry):
    item = os.stat(entry)
    if not stat.S_ISREG(item.st_mode) or item.st_size > MAX_SOURCE:
        bypass()
    with open(entry, "rb") as f:
        data = f.read(MAX_SOURCE + 1)
    # Be conservative: a comment or unusual whitespace may cause a harmless
    # miss. Never reuse a single-file product for a local or package import.
    if (
        len(data) > MAX_SOURCE
        or b"pub" in data
        or b"export" in data
        or any(
            not tail.lstrip().startswith((b"std.", b"chicken."))
            for tail in data.split(b"import")[1:]
        )
    ):
        bypass()
    return data, (item.st_dev, item.st_ino, item.st_ctime_ns, item.st_size)


def fingerprint(data, options):
    h = hashlib.sha256(b"Kun-run-v1\0")
    h.update(sys.version.encode())
    h.update(os.fsencode(ROOT) + b"\0")
    h.update(repr(options).encode())
    h.update(hashlib.sha256(data).digest())
    files = [
        "bin/kun",
        "bin/chicken",
        "bin/kun-front",
        "bin/kun-front-core",
        "bin/kun-high-checked" if "--checked" in options else "bin/kun-high",
        "bin/kun-feed25",
        "bin/chicken-feed",
        "bin/chickenc",
        "view/aviary.feed",
        "seed/egg-system",
    ]
    if os.path.isfile(ROOT + "/bin/kun-unit"):
        files.append("bin/kun-unit")
    for folder, extensions in (
        ("tools", (".py",)),
        ("stdlib/kun", (".kun",)),
        ("stdlib/hcl", (".body", ".types")),
    ):
        if folder.startswith("stdlib/") and b"import" not in data and b"async" not in data:
            continue
        files.extend(
            folder + "/" + s
            for s in sorted(os.listdir(ROOT + "/" + folder))
            if s.endswith(extensions)
        )
    for name in files:
        path = ROOT + "/" + name
        item = os.stat(path)
        if not stat.S_ISREG(item.st_mode):
            bypass()
        h.update(os.fsencode(name) + b"\0")
        # Installed components are trusted. Detect edits, metadata-only
        # changes and atomic replacements without reading megabytes on each
        # hit. User source and cached CVM contents are always hashed in full.
        h.update(
            repr(
                (
                    item.st_dev,
                    item.st_ino,
                    item.st_mode,
                    item.st_size,
                    item.st_mtime_ns,
                    item.st_ctime_ns,
                )
            ).encode()
        )
    return h.hexdigest()


def artifact(path, maxbytes):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(fd)
        if (
            not stat.S_ISREG(st.st_mode)
            or st.st_uid != os.geteuid()
            or st.st_nlink != 1
            or st.st_mode & 0o077
            or st.st_size > maxbytes
        ):
            return b""
        return f.read(maxbytes + 1)


def checksum(key, payload):
    return hashlib.sha256(key.encode("ascii") + payload).hexdigest().encode("ascii") + b"\n"


def hit(path, key):
    try:
        payload = artifact(path, MAX_CVM)
        return (
            payload.startswith(b"CHV1")
            and 9 <= len(payload) <= MAX_CVM
            and (len(payload) - 4) % 5 == 0
            and artifact(path + ".sum", 65) == checksum(key, payload)
        )
    except OSError:
        return False


def run_child(program, args, actions=(), env=None):
    # Python ignores SIGPIPE. Guest programs must retain the shell default.
    pid = os.posix_spawn(
        program,
        [program, *args],
        os.environ if env is None else env,
        file_actions=actions,
        setsigdef=(13,),
    )
    code = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
    return 128 - code if code < 0 else code


def prepare(cache, entry, options, data, stamp):
    key = fingerprint(data, options)
    path = os.path.join(cache, key + ".cvm")
    if hit(path, key):
        log("HIT " + key[:12])
        return path
    log("MISS " + key[:12])
    # Parallel misses can compile independently. They replace complete files
    # in one directory. An interrupted publish fails the paired checksum test.
    import tempfile

    with tempfile.TemporaryDirectory(dir=cache, prefix=".build-") as stage:
        obj = os.path.join(stage, "result.cvm")
        rc = run_child(CHICKEN, ["bytecode", *options, entry, obj])
        if rc:
            raise SystemExit(rc)
        after, post_stamp = source_bytes(entry)
        if after != data or stamp != post_stamp or key != fingerprint(after, options):
            return None
        os.chmod(obj, 0o600)
        payload = artifact(obj, MAX_CVM)
        if not payload.startswith(b"CHV1"):
            return None
        check = obj + ".sum"
        with open(check, "xb") as f:
            f.write(checksum(key, payload))
        os.chmod(check, 0o600)
        os.replace(obj, path)
        os.replace(check, path + ".sum")
    return path


def report(fd, entry):
    if not os.fstat(fd).st_size:
        return
    import shutil

    awk = shutil.which("awk")
    source = entry if os.path.isabs(entry) else "./" + entry
    if awk and os.path.isfile(source):
        env = dict(
            os.environ,
            CHICKEN_SOURCE=entry,
            CHICKEN_LIB=ROOT + "/stdlib/kun",
            CHICKEN_MODULES="",
            LC_ALL="C",
        )
        # Identical diagnostic mapper to bin/chicken, using the current path
        # even when another file with the same contents populated this entry.
        os.lseek(fd, 0, 0)
        try:
            rc = run_child(
                awk,
                ["-f", ROOT + "/bin/hcl-report.awk", "/dev/stdin", source],
                [(os.POSIX_SPAWN_DUP2, fd, 0), (os.POSIX_SPAWN_DUP2, 2, 1)],
                env,
            )
            if not rc:
                return
        except OSError:
            pass
    os.lseek(fd, 0, 0)
    while block := os.read(fd, 65536):
        sys.stderr.buffer.write(block)


def main():
    options, entry, args = parse()
    try:
        data, stamp = source_bytes(entry)
        cache = private_dir()
        # Keep the same stderr capture and descriptor conventions as chicken
        # run. No cache descriptor survives exec into the application.
        fd = os.open(cache, os.O_TMPFILE | os.O_RDWR, 0o600)
        path = prepare(cache, entry, options, data, stamp)
        if not path:
            bypass()
    except (OSError, ValueError):
        bypass()
    # A guest can have side effects. Never retry once it has been launched.
    try:
        rc = run_child(VM, [path, *args], [(os.POSIX_SPAWN_DUP2, fd, 2)])
        report(fd, entry)
        return rc
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except OSError as exc:
        print("Kun cache: " + str(exc), file=sys.stderr)
        sys.exit(74)
