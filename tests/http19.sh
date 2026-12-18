#!/bin/sh
# Offline interoperability and framing tests. All sockets bind IPv4 loopback.
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
printf '%s\n' '查询鸟种 游隼' 'HTTP 200' '{"count":5}' >"$tmp/expected"
timeout -k 2s 40s bin/kun run --checked examples/http-loopback.kun >"$tmp/actual"
cmp "$tmp/expected" "$tmp/actual"

cat >"$tmp/fixture.kun" <<'KUN'
import std.os
import std.net
import std.http

fn server() {
    let fd = net.listen(0)
    if fd < 0 { exit(1) }
    println(net.port(fd))
    let peer = net.accept(fd)
    net.close(fd)
    if peer < 0 || net.timeout(peer, 500) != 0 { exit(2) }
    match http.read_request(peer) {
        Err(why) => {
            print("ERR ")
            println(why)
        }
        Ok(m) => {
            if m.status != 0 || http.header(m, "unknown") != "" { exit(3) }
            if http.reply(peer, 200, "text/plain\r\nBad: x", "") >= 0 { exit(4) }
            if http.reply(peer, 204, "text/plain", "not empty") >= 0 { exit(5) }
            if http.reply(peer, 1000, "text/plain", "") >= 0 { exit(6) }
            println(m.method)
            println(m.path)
            println(http.header(m, "HoSt"))
            println(m.content_type)
            if http.reply(peer, 201, "application/octet-stream", m.body) != 0 { exit(7) }
        }
    }
    net.close(peer)
}

fn arg(i: int) -> string {
    match os.arg(i) {
        Ok(v) => return v
        Err(why) => { println(why); exit(8) }
    }
    return ""
}

fn client(mode: string) {
    let s = arg(1)
    let port = 0
    let i = 0
    while i < len(s) { port = port * 10 + int(s[i]) - 48; i = i + 1 }
    let response: Result<http_message, string> = http.get("localhost", port, "/bad\r\nx: header")
    match response { Ok(_) => exit(9), Err(_) => {} }
    response = http.post("localhost", port, "/", "text/plain\nX: bad", "")
    match response { Ok(_) => exit(10), Err(_) => {} }
    if mode == "GET" {
        response = http.get("127.0.0.1", port, "/birds?q=%41")
    } else {
        response = http.post("localhost", port, "/birds", "text/plain", "鸟\0🐔")
    }
    match response {
        Err(problem) => {
            print("ERR ")
            println(problem)
        }
        Ok(m) => {
            if m.method != "" || m.path != "" { exit(11) }
            println(m.status)
            println(m.content_type)
            println(http.header(m, "x-ref"))
            print(m.body)
        }
    }
}

fn main() {
    if os.argc() == 0 { server() }
    else { client(arg(0)) }
}
KUN
bin/kun build "$tmp/fixture.kun" "$tmp/fixture"

timeout -k 2s 65s python3 -I -B -X utf8 - "$tmp/fixture" <<'PY'
from pathlib import Path
import contextlib
import errno
import select
import socket
import subprocess
import sys
import time

app = Path(sys.argv[1])
addr = '127.0.0.1'
MAX = bytes(range(256)) * 256

@contextlib.contextmanager
def launch(*args):
    proc = subprocess.Popen([app, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        yield proc
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        proc.stdout.close()
        proc.stderr.close()

def finish(proc):
    out, err = proc.communicate(timeout=9)
    assert proc.returncode == 0 and not err, (proc.returncode, err[:512], out[:80])
    return out

def split_write(sock, data):
    for n in (1, 4, 11, 31, 79, 1, 1):
        if not data:
            return
        sock.sendall(data[:n])
        data = data[n:]
        time.sleep(.001)
    if data:
        sock.sendall(data)

def client(data, expected=None, method='GET'):
    with socket.socket() as listener:
        listener.bind((addr,0))
        listener.listen()
        listener.settimeout(6)
        port = listener.getsockname()[1]
        with launch(method, str(port)) as proc:
            sock, _ = listener.accept()
            with sock:
                sock.settimeout(6)
                payload = b''
                while b'\r\n\r\n' not in payload:
                    more = sock.recv(4096)
                    assert more
                    payload += more
                headers, body = payload.split(b'\r\n\r\n',1)
                rows = headers.split(b'\r\n')
                if method == 'GET':
                    assert rows[0] == b'GET /birds?q=%41 HTTP/1.1'
                    assert ('Host: 127.0.0.1:%d'%port).encode() in rows
                else:
                    assert rows[0] == b'POST /birds HTTP/1.1'
                    assert ('Host: localhost:%d'%port).encode() in rows
                    assert b'Content-Type: text/plain' in rows
                    ref = "鸟\0🐔".encode()
                    assert b'Content-Length: 8' in rows
                    while len(body)<len(ref):
                        part = sock.recv(32)
                        assert part
                        body += part
                    assert body==ref
                assert b'Connection: close' in rows
                try:
                    split_write(sock, data)
                    if expected is None or data.startswith(b'HTTP/1.0'):
                        sock.shutdown(socket.SHUT_WR)
                except OSError as exc:
                    assert expected is None and exc.errno in (errno.EPIPE,errno.ECONNRESET,errno.ENOTCONN)
                out = finish(proc)
                if expected is None:
                    assert out.startswith(b'ERR HTTP '), out[:100]
                else:
                    assert out==expected, (len(out),out[:80],expected[:80])

def server(data, expected=None):
    with launch() as proc:
        assert select.select([proc.stdout], [], [], 5)[0]
        port = int(proc.stdout.readline())
        with socket.create_connection((addr,port), timeout=6) as sock:
            if data is not None:
                try:
                    split_write(sock, data)
                    if expected is None:
                        sock.shutdown(socket.SHUT_WR)
                except OSError as exc:
                    assert expected is None and exc.errno in (errno.EPIPE,errno.ECONNRESET,errno.ENOTCONN)
            if expected is not None:
                reply = bytearray()
                while True:
                    part = sock.recv(8192)
                    if not part: break
                    reply.extend(part)
                headers, raw = reply.split(b'\r\n\r\n',1)
                assert headers.startswith(b'HTTP/1.1 201 Created\r\n')
                assert b'Connection: close' in headers
                assert b'Content-Type: application/octet-stream' in headers
                assert ('Content-Length: %d'%len(expected)).encode() in headers
                assert raw == expected, (len(raw),len(expected))
                assert finish(proc)==b'POST\n/echo\nlocalhost\ntext/plain\n'
            else:
                out = finish(proc)
                assert out.startswith(b'ERR HTTP '), out
                if data is None: assert b'timeout' in out

prefix = b'HTTP/1.1 200 OK\r\n'
fields = b'Transfer-Encoding: Chunked\r\n'
chunk = (b'1;foo="a b"\r\n\xe9\r\n2\r\n\xb8\x9f\r\n4\r\n\xf0\x9f\x90\x94\r\n'
         b'0\r\nX-End: ok\r\n\r\n')
client(b'HTTP/1.1 100 Continue\r\n\r\n'+prefix+fields+
       b'X-Ref:\t 42 \t\r\ncontent-type: text/plain\r\n\r\n'+chunk,
       "200\ntext/plain\n42\n鸟🐔".encode(), 'POST')
client(b'HTTP/1.0 404 Missing\r\n\r\nmissing', b'404\n\n\nmissing')
client(b'HTTP/1.1 204 No Content\r\n\r\n', b'204\n\n\n')
client(prefix+b'Content-Length: 65536\r\n\r\n'+MAX,b'200\n\n\n'+MAX)
for bad in (
    b'HTTP/2 200 OK\r\n\r\n',
    b'HTTP/1.1 0xx Bad\r\n\r\n',
    b'HTTP/1.1 101 Switching Protocols\r\n\r\n',
    prefix+b'Content-Length: 4\r\n\r\nabc',
    prefix+b'Content-Length: 65537\r\n\r\n',
    prefix+b'Content-Length: 1\r\nContent-Length: 1\r\n\r\nx',
    prefix+fields+b'Content-Length: 0\r\n\r\n',
    prefix+b'Transfer-Encoding: gzip\r\n\r\n',
    prefix+fields+b'\r\nf;=\r\n',
    prefix+fields+b'\r\n1\r\nx\n',
    prefix+fields+b'\r\n0\r\nHost: forbidden\r\n\r\n',
    prefix+b'X-Test: '+b'z'*8192+b'\r\n\r\n',
    prefix+b'\r\n'+MAX+b'x',
):
    client(bad)
start = b'POST /echo HTTP/1.1\r\n'
hdr = start+b'Host: localhost\r\nContent-Type: text/plain\r\n'
server(hdr+fields+b'\r\n'+chunk, '鸟🐔'.encode())
server(hdr+b'content-length: 65536\r\n\r\n'+MAX, MAX)
server(hdr+b'\r\n',b'')
for bad in (
    start+b'\r\n',
    hdr+b'Host: duplicate\r\n\r\n',
    hdr+b'Content-Length: -1\r\n\r\n',
    hdr+b'Content-Length: 1\r\n'+fields+b'\r\n',
    hdr+b' bad: fold\r\n\r\n',
    hdr+b'Bad : field\r\n\r\n',
    hdr+b'X: \0\r\n\r\n',
    b'GET /%xx HTTP/1.1\r\nHost: localhost\r\n\r\n',
    b'GET / HTTP/1.1\nHost: localhost\r\n\r\n',
    None,
):
    server(bad)
PY
printf '%s\n' 'PASS: std.http checked Kun loopback, native GET/POST, binary bodies, chunked and close framing, interim status, bounded headers, timeouts and malformed messages.'
