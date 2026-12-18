"""Process-local native pass sessions. No sockets, daemon or disk cache."""
import atexit
from collections import Counter, OrderedDict
import os
from pathlib import Path
import select
import struct
import subprocess
import threading
import time

_U32 = struct.Struct('<I')
_LIMIT = 2 * 1024 * 1024
_SESSIONS = {}
_LOCK = threading.RLock()
_OWNER = os.getpid()
_COUNTS = Counter()
_WIRE = {'ir': (b'\0K31', b'IR31'), 'eg': (b'-31003100\n', b'EG31')}


def _path_id(path):
    s = path.stat()
    return path, s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def _wait(fd, writing, deadline):
    delay = deadline-time.monotonic()
    if delay <= 0:
        raise TimeoutError("native pass deadline exceeded")
    rd, wr, _ = select.select([] if writing else [fd], [fd] if writing else [], [], delay)
    if not rd and not wr:
        raise TimeoutError("native pass pipe timeout")


def _write(fd, data, deadline):
    left = memoryview(data)
    while left:
        try:
            n = os.write(fd, left)
        except BlockingIOError:
            _wait(fd, True, deadline)
            continue
        if not n:
            raise BrokenPipeError("short native pass write")
        left = left[n:]


def _read(fd, count, deadline):
    out = bytearray()
    while len(out) < count:
        try:
            chunk = os.read(fd,count-len(out))
        except BlockingIOError:
            _wait(fd,False,deadline)
            continue
        if not chunk:
            raise BrokenPipeError("truncated native pass reply")
        out.extend(chunk)
    return bytes(out)


class _Session:
    def __init__(self, identity, kind):
        self.identity = identity
        self.path = identity[0]
        self.kind = kind
        self.child = None
        self.legacy = False
        self.cache = OrderedDict()
        self.weight = 0
        self.calls = 0
        self.volume = 0

    def stop(self,graceful=False):
        child,self.child = self.child,None
        if child is None:
            return
        if graceful and child.poll() is None:
            try:
                end = b"0\n" if self.kind=="eg" else _U32.pack(0)
                _write(self.tx,end,time.monotonic()+0.05)
                child.stdin.close()
                # Wait on the pipe rather than a millisecond polling loop.
                select.select([self.rx],[],[],0.05)
            except (OSError,ValueError):
                pass
        child.stdin.close()
        child.stdout.close()
        if child.poll() is None:
            child.kill()
        child.wait()

    def connect(self):
        if self.child is not None and (self.child.poll() is not None or
                self.calls >= 512 or self.volume >= 32 * 1024 * 1024):
            self.stop(graceful=True)
        if self.child is not None or self.legacy:
            return
        self.child = subprocess.Popen([str(self.path)],stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,bufsize=0)
        _COUNTS['spawn'] += 1
        self.calls = self.volume = 0
        self.tx = self.child.stdin.fileno()
        self.rx = self.child.stdout.fileno()
        os.set_blocking(self.tx,False)
        os.set_blocking(self.rx,False)
        hello,ack = _WIRE[self.kind]
        # No guest payload has been sent. An older executable may wait for
        # EOF, or explicitly reject the new hello. Use its original protocol.
        deadline = time.monotonic()+0.4
        try:
            _write(self.tx,hello,deadline)
            if _read(self.rx,4,deadline)!=ack:
                raise ValueError('unsupported stream protocol')
        except (ValueError,OSError):
            self.stop()
            self.legacy=True
            _COUNTS['legacy']+=1

    def request(self, payload, timeout, limit):
        self.connect()
        if self.legacy:
            return _single(self.path,payload,timeout,limit), 'legacy'
        self.calls+=1
        self.volume+=len(payload)
        deadline=time.monotonic()+timeout
        # EG300 is already self-delimiting by its postfix token count.
        if self.kind=='ir':
            _write(self.tx,_U32.pack(len(payload)),deadline)
        _write(self.tx,payload,deadline)
        n=_U32.unpack(_read(self.rx,4,deadline))[0]
        if not 0<n<=limit:
            raise ValueError("invalid native pass frame length")
        return _read(self.rx,n,deadline), ('start' if self.calls==1 else 'reuse')

    def remember(self,key,data):
        weight=len(key)+len(data)
        if weight>_LIMIT: return
        while len(self.cache)>=96 or self.weight+weight>_LIMIT:
            k,v=self.cache.popitem(last=False)
            self.weight-=len(k)+len(v)
        self.cache[key]=data
        self.weight+=weight


def _single(path,payload,timeout,limit):
    _COUNTS['single']+=1
    p=subprocess.run([str(Path(path).resolve())],input=payload,capture_output=True,timeout=timeout,check=False)
    if p.returncode or len(p.stdout)>limit:
        why=p.stderr[:320].decode('utf-8','replace').strip()
        raise ValueError(f'native pass exit {p.returncode} {why}')
    return p.stdout


def close():
    """Release all workers now; also called when the compiler exits."""
    with _LOCK:
        for session in _SESSIONS.values():
            session.stop(graceful=True)
        _SESSIONS.clear()


def _fork_child():
    # Never terminate or share the parent's children after fork.
    global _LOCK, _OWNER
    for s in _SESSIONS.values():
        if s.child is not None:
            s.child.stdin.close()
            s.child.stdout.close()
            s.child.returncode=0
    _SESSIONS.clear()
    _COUNTS.clear()
    _OWNER=os.getpid()
    _LOCK=threading.RLock()


atexit.register(close)
if hasattr(os,'register_at_fork'):
    os.register_at_fork(after_in_child=_fork_child)


def stats():
    with _LOCK:
        return dict(_COUNTS)


def invoke(path,kind,payload,decode,timeout,limit):
    """Cache immutable replies only. Decode and validate every use anew."""
    if os.getpid()!=_OWNER:
        _fork_child()
    payload=bytes(payload)
    with _LOCK:
        if os.getenv('KUN_PASS_IPC')=='off':
            raw=_single(path,payload,timeout,limit)
            return decode(raw),len(raw),'single'
        identity=_path_id(Path(path).resolve())
        s=_SESSIONS.get(kind)
        if s is None or s.identity!=identity:
            if s is not None:s.stop()
            s=_SESSIONS[kind]=_Session(identity,kind)
        try:
            if payload in s.cache:
                s.cache.move_to_end(payload)
                raw,via=s.cache[payload],'cache'
            else:
                raw,via=s.request(payload,timeout,limit)
            if len(raw)>limit:
                raise ValueError("oversized native pass reply")
            result=decode(raw)
            if via not in ('cache','legacy'):
                s.remember(payload,raw)
            _COUNTS[via]+=1
            return result,len(raw),via
        except BaseException:
            # A rejected response must not become a cache entry or desync
            # the next request. Never retry a request after a successful hello.
            s.stop()
            _SESSIONS.pop(kind,None)
            raise
