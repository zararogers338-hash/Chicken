#!/bin/sh
# All traffic is ephemeral TCP on the IPv4 loopback interface.
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
printf '%s\n' '收到鸟名：游隼' '观测数量：42' >"$tmp/expected"
timeout 20 bin/kun run --checked examples/net-loopback.kun >"$tmp/vm"
bin/kun build examples/net-loopback.kun "$tmp/loop"
timeout 15 "$tmp/loop" >"$tmp/native"
cmp "$tmp/expected" "$tmp/vm"
cmp "$tmp/vm" "$tmp/native"

cat >"$tmp/check.kun" <<'KUN'
import std.net
fn require(ok: bool, number: int) {
    if !ok { println(number); exit(1) }
}
fn main() {
    require(net.listen(-1) < 0 && net.listen(65536) < 0, 1)
    require(net.connect("127.0.0.1", 0) < 0, 2)
    require(net.connect("127.0.0.1.", 1) == -22, 3)
    require(net.connect("127.000.0.1", 1) == -22, 4)
    require(net.connect("127.0.0.256", 1) == -22, 5)
    require(net.connect("127.0..1", 1) == -22, 6)
    require(net.connect("127.0.0.1\0", 1) == -22, 7)
    require(net.close(1) == -9 && net.close(65536) < 0, 8)
    let fd = open("examples/add.kun")
    require(fd != 18446744073709551615u, 9)
    require(net.close(int(fd)) < 0 && close(fd) == 1u, 10)
    let listen_fd = net.listen(0)
    require(listen_fd >= 3, 11)
    let port = net.port(listen_fd)
    require(port > 0 && port <= 65535, 12)
    require(net.listen(port) < 0, 13)
    require(net.timeout(listen_fd, 0) == -22 && net.timeout(listen_fd, 60001) == -22, 14)
    require(net.timeout(listen_fd, 25) == 0, 15)
    require(net.accept(listen_fd) == -11, 16)
    let a = net.connect("127.0.0.1", port)
    require(a >= 3, 17)
    let b = net.accept(listen_fd)
    require(b >= 3 && net.port(b) == port, 18)
    require(net.close(listen_fd) == 0, 19)
    require(net.timeout(b, 25) == 0, 20)
    match net.recv(b, 32) {
        Ok(_) => exit(21)
        Err(e) => require(e == "receive timeout", 22)
    }
    match net.recv(a, 65537) {
        Ok(_) => exit(23)
        Err(e) => require(e == "invalid receive size", 24)
    }
    require(net.send(a, "") == 0, 25)
    require(net.send(a, "x") == 1, 26)
    require(net.shutdown_write(a) == 0, 27)
    require(net.send(a, "y") == -32, 28)
    match net.recv_exact(b, 2) {
        Ok(_) => exit(29)
        Err(e) => require(e == "unexpected end of stream", 30)
    }
    match net.recv(b, 1) {
        Ok(s) => require(s == "", 31)
        Err(_) => exit(32)
    }
    require(net.send(b, "ok") == 2, 33)
    match net.recv_exact(a, 2) {
        Ok(s) => require(s == "ok", 34)
        Err(_) => exit(35)
    }
    require(net.close(b) == 0 && net.close(a) == 0 && net.close(a) < 0, 36)
    match net.recv(2, 3) {
        Ok(_) => exit(37)
        Err(e) => require(e == "invalid TCP socket", 38)
    }
    println(42)
}
KUN
timeout 20 bin/kun run --checked "$tmp/check.kun" >"$tmp/count"
test "$(cat "$tmp/count")" = 42

# An independent Python client splits one frame in the middle of a UTF-8
# character. The payload also includes NULs, invalid text bytes and the
# largest supported block. Send the reply after receiving a half-close.
cat >"$tmp/server.kun" <<'KUN'
import std.net
fn main() {
    let fd = net.listen(0)
    if fd < 0 { exit(1) }
    println(net.port(fd))
    let conn = net.accept(fd)
    if conn < 0 || net.close(fd) != 0 { exit(2) }
    match net.recv_exact(conn, 65536) {
        Err(e) => { println(e); exit(3) }
        Ok(data) => {
            match net.recv(conn, 1) {
                Ok(end) => { if end != "" { exit(4) } }
                Err(_) => exit(5)
            }
            if net.send(conn, data) != len(data) { exit(6) }
        }
    }
    if net.close(conn) != 0 { exit(7) }
}
KUN
bin/kun bytecode "$tmp/server.kun" "$tmp/server.cvm"
bin/kun build --checked "$tmp/server.kun" "$tmp/server"
timeout 30 python3 -I -B - "$tmp" <<'PY'
from pathlib import Path
import socket, subprocess, sys, time
folder = Path(sys.argv[1])
payload = ("🐔".encode("utf-8") + bytes(range(256)) * 256)[:65536]
for cmd in (["bin/kun", "run", folder / "server.cvm"], [folder / "server"]):
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL) as p:
        try:
            port = int(p.stdout.readline())
            with socket.create_connection(("127.0.0.1", port), timeout=8) as c:
                c.sendall(payload[:2])
                time.sleep(.03)
                c.sendall(payload[2:])
                c.shutdown(socket.SHUT_WR)
                echoed = bytearray()
                while True:
                    block = c.recv(4096)
                    if not block:
                        break
                    echoed.extend(block)
            assert p.wait(timeout=5) == 0 and echoed == payload, (p.returncode, len(echoed))
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
PY
printf '%s\n' 'PASS: std.net loopback TCP, checked VM/native ELF, timeouts, socket validation, half-close, SIGPIPE and 65536-byte fragmented echo.'
