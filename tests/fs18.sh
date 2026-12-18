#!/bin/sh
# Isolate all filesystem effects, including failures, from the source tree.
set -eu
export LC_ALL=C
cd "$(dirname "$0")/.."
kun=$PWD/bin/kun
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 1' INT TERM HUP
cd "$tmp"
umask 077

cat > trial.kun <<'KUN'
import std.fs

fn ok(value: Result<int, string>, expected: int) {
    match value {
        Ok(n) => { if n != expected { println(n); exit(20) } }
        Err(e) => { println(e); exit(21) }
    }
}

fn reject(value: Result<int, string>) {
    match value {
        Ok(n) => { println(n); exit(22) }
        Err(e) => { if len(e) == 0 { exit(23) } }
    }
}

fn reject_read(path: string) {
    match fs.read_text(path) {
        Ok(_) => exit(24)
        Err(e) => { if len(e) == 0 { exit(25) } }
    }
}

fn verify(path: string, expected: string) {
    let result = fs.read_text(path)
    kfc()
    match result {
        Ok(value) => { if value != expected { exit(26) } }
        Err(e) => { println(e); exit(27) }
    }
}

fn main() {
    if fs.exists("新 目录") || !fs.is_dir(".") || !fs.is_dir("/") { exit(30) }
    ok(fs.mkdir("新 目录"), 0)
    reject(fs.mkdir("新 目录"))
    if !fs.is_dir("新 目录") { exit(31) }
    let path = "新 目录/表 🐤"
    let dest = "新 目录/保存"
    let msg = "一\0二\n"
    reject(fs.append_text(path, "must not create"))
    ok(fs.write_text(path, msg), 8)
    reject(fs.write_text(path, "must not truncate"))
    if !fs.exists(path) || fs.is_dir(path) { exit(32) }
    ok(fs.size(path), 8)
    ok(fs.append_text(path, "done"), 4)
    verify(path, "一\0二\ndone")
    reject(fs.rmdir("新 目录"))
    reject(fs.remove("新 目录"))
    reject(fs.size("新 目录"))
    ok(fs.write_text(dest, ""), 0)
    reject(fs.rename(path, dest))
    verify(dest, "")
    verify(path, "一\0二\ndone")
    ok(fs.remove(dest), 0)
    ok(fs.rename(path, dest), 0)
    if fs.exists(path) { exit(33) }
    verify(dest, "一\0二\ndone")
    ok(fs.remove(dest), 0)
    reject(fs.remove(dest))
    ok(fs.rmdir("新 目录"), 0)
    if fs.exists("新 目录") { exit(34) }
    reject(fs.write_text("", "x"))
    reject(fs.write_text("truncated\0suffix", "x"))
    reject(fs.rename("input", "truncated\0suffix"))
    if fs.exists("truncated") { exit(35) }
    let bad = array(byte, 1)
    bad[0] = byte(255)
    reject(fs.write_text("bad", freeze(bad, 1)))
    if fs.exists("bad") { exit(36) }
    reject_read("missing")
    reject_read("bad-utf8")
    reject_read("too-long")
    reject_read("pipe")
    reject(fs.append_text("pipe", "x"))
    ok(fs.size("huge"), 4294967297i)
    if !fs.exists("link") || fs.is_dir("dirlink") { exit(37) }
    reject(fs.size("link"))
    reject(fs.append_text("link", "x"))
    reject(fs.write_text("link", "x"))
    reject_read("link")
    ok(fs.remove("link"), 0)
    verify("input", "untouched")
    let i = 0
    while i < 48 {
        reject_read(".")
        reject_read("bad-utf8")
        verify("input", "untouched")
        i = i + 1
    }
    match fs.read_text("limit") {
        Ok(s) => {
            if len(s) != 131072 { exit(38) }
            ok(fs.write_text("copy", s), 131072)
        }
        Err(why) => { println(why); exit(39) }
    }
    println("fs complete")
}
KUN

"$kun" bytecode --checked trial.kun trial.cvm
"$kun" build trial.kun trial
for engine in vm native; do
    mkdir "$engine"
    (
        cd "$engine"
        printf untouched >input
        ln -s input link
        ln -s . dirlink
        mkfifo pipe
        printf '\355\240\200' >bad-utf8
        truncate -s 4294967297 huge
        dd if=/dev/zero bs=4096 count=32 2>/dev/null | tr '\000' a >limit
        cp limit too-long
        printf x >>too-long
        ulimit -n 32
        if [ "$engine" = vm ]; then
            timeout 30 "$kun" run ../trial.cvm >output
        else
            timeout 30 ../trial >output
        fi
        grep -qx 'fs complete' output
        cmp limit copy
        [ "$(stat -c %a copy)" = 600 ]
        [ "$(cat input)" = untouched ]
        [ ! -e truncated ] && [ ! -e bad ]
    )
done
echo 'PASS: std.fs checked VM and standalone ELF, UTF-8, size limits, short blocks, no clobber, symlinks and descriptor cleanup.'
