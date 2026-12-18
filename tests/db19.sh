#!/bin/sh
# One file per temporary directory, including SQLite journals.
set -eu
cd "$(dirname "$0")/.."
root=$PWD
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
cat >"$tmp/trial.kun" <<'KUN'
import std.db
import std.task

fn require(ok: bool, step_id: int) {
    if !ok {
        print(step_id)
        print(" ")
        println(db.error())
        exit(90)
    }
}

fn must_int(r: Result<int, string>) -> int {
    match r {
        Ok(n) => return n
        Err(why) => { println(why); exit(91) }
    }
    return 0
}

fn must_text(r: Result<string, string>) -> string {
    match r {
        Ok(t) => return t
        Err(why) => { println(why); exit(92) }
    }
    return ""
}

fn must_float(r: Result<float, string>) -> float {
    match r {
        Ok(n) => return n
        Err(why) => { println(why); exit(93) }
    }
    return 0.0
}

fn failure(r: Result<int, string>) {
    match r {
        Ok(_) => exit(94)
        Err(why) => require(len(why) > 0, 95)
    }
}

fn bad_text(r: Result<string, string>) {
    match r {
        Ok(_) => exit(96)
        Err(why) => require(len(why) > 0, 97)
    }
}

fn extrema(h: int) {
    let q = db.prepare(h, "SELECT ?, ?, ?, ?")
    require(q > 0, 70)
    let lo = -9223372036854775808
    let hi = int(9223372036854775807u)
    require(db.bind_int(q, 1, lo) == 0, 71)
    require(db.bind_int(q, 2, hi) == 0, 72)
    require(db.bind_float(q, 3, -0.1) == 0, 73)
    require(db.bind_float(q, 4, 123456.875) == 0, 74)
    require(db.step(q) == 1, 75)
    require(must_int(db.column_int(q, 0)) == lo, 76)
    require(must_int(db.column_int(q, 1)) == hi, 77)
    require(must_float(db.column_float(q, 2)) == -0.1, 78)
    require(must_float(db.column_float(q, 3)) == 123456.875, 79)
    require(db.finalize(q) == 0, 80)
}

fn main() {
    require(db.open("bad\0path") < 0, 1)
    require(len(db.error()) > 0, 2)
    let h = db.open("观测 data.sqlite3")
    require(h > 0, 3)
    require(db.exec(h, "CREATE TABLE birds(id INTEGER PRIMARY KEY, label TEXT UNIQUE, epoch INTEGER, weight REAL, info, data BLOB)") == 0, 4)
    require(db.exec(h, "DROP TABLE birds; SELECT 1") < 0, 5)
    require(db.exec(h, "INSERT INTO birds(label) VALUES (?)") < 0, 6)
    require(db.exec(h, "SELECT 1") < 0, 7)
    require(db.prepare(h, "SELECT FROM") < 0, 8)
    require(db.prepare(h, "SELECT 1\0abc") < 0, 9)
    require(db.begin(h) == 0, 10)
    let s = db.prepare(h, "INSERT INTO birds (label,epoch,weight,info,data) VALUES (?, ?, ?, ?, ?); -- one statement")
    require(s > 0, 11)
    require(db.close(h) < 0, 12)
    require(db.bind_int(s, 0, 0) < 0, 13)
    require(db.bind_int(s, 6, 0) < 0, 14)
    let label = "游隼' ; DROP TABLE birds; --\0🐔"
    require(db.bind_text(s, 1, label) == 0, 15)
    require(db.bind_int(s, 2, int(1797471691167u)) == 0, 16)
    require(db.bind_float(s, 3, -1.25) == 0, 17)
    require(db.bind_null(s, 4) == 0, 18)
    require(db.step(s) < 0, 19)
    let raw = array(byte, 3)
    raw[0] = byte(255)
    raw[2] = byte(254)
    let value = freeze(raw, 3)
    require(db.bind_text(s, 5, value) < 0, 20)
    require(db.bind_blob(s, 5, value) == 0, 21)
    require(db.step(s) == 0, 22)
    require(db.changes(h) == 1 && must_int(db.last_id(h)) == 1, 23)
    require(db.step(s) < 0, 24)
    require(db.reset(s) == 0, 25)
    require(db.step(s) < 0, 26)
    require(db.finalize(s) == 0, 27)
    require(db.finalize(s) < 0, 28)
    require(db.commit(h) == 0, 29)
    require(db.begin(h) == 0, 30)
    require(db.exec(h, "DELETE FROM birds") == 0, 31)
    require(db.rollback(h) == 0, 32)
    require(db.close(h) == 0, 33)
    let db2 = db.open("观测 data.sqlite3")
    require(db2 > 0 && db2 != h && db.close(h) < 0, 34)
    let q = db.prepare(db2, "SELECT label,epoch,weight,info,data FROM birds WHERE label = ?")
    require(q > 0 && db.step(s) < 0, 35)
    require(db.column_count(q) == 5, 36)
    require(must_text(db.column_name(q, 0)) == "label", 37)
    failure(db.column_int(q, 1))
    require(db.bind_text(q, 1, label) == 0, 38)
    require(db.step(q) == 1, 39)
    require(must_text(db.column_text(q, 0)) == label, 40)
    require(must_int(db.column_int(q, 1)) == int(1797471691167u), 41)
    require(must_float(db.column_float(q, 2)) == -1.25, 42)
    require(db.is_null(q, 3) && db.column_type(q, 3) == 5, 43)
    require(must_text(db.column_blob(q, 4)) == value, 44)
    require(db.column_type(q, 5) < 0, 45)
    failure(db.column_int(q, 3))
    failure(db.column_int(q, 2))
    bad_text(db.column_text(q, 4))
    require(db.step(q) == 0, 46)
    require(db.finalize(q) == 0, 47)
    extrema(db2)
    let child = task.fork()
    if child == 0 {
        if db.close(db2) >= 0 { exit(81) }
        if db.open(":memory:") >= 0 { exit(82) }
        exit(0)
    }
    require(child > 0 && task.join(child) == 0, 48)
    require(db.close(db2) == 0, 49)
    let memory = db.open(":memory:")
    require(memory > 0, 50)
    require(db.exec(memory, "CREATE TABLE x(i INTEGER UNIQUE)") == 0, 51)
    require(db.exec(memory, "INSERT INTO x VALUES(7)") == 0, 52)
    let ins = db.prepare(memory, "INSERT INTO x VALUES(?)")
    require(ins > 0 && db.bind_int(ins, 1, 7) == 0, 53)
    require(db.step(ins) < 0 && len(db.error()) > 0, 54)
    require(db.reset(ins) == 0 && db.bind_int(ins, 1, 8) == 0, 55)
    require(db.step(ins) == 0 && db.finalize(ins) == 0, 56)
    let more = db.prepare(memory, "SELECT zeroblob(65537), '', x''")
    require(more > 0 && db.step(more) == 1, 57)
    bad_text(db.column_blob(more, 0))
    require(must_text(db.column_text(more, 1)) == "", 58)
    require(must_text(db.column_blob(more, 2)) == "", 59)
    require(db.finalize(more) == 0 && db.close(memory) == 0, 60)
    println("OK")
}
KUN
cd "$tmp"
"$root/bin/kun" build trial.kun trial
timeout -k 2s 25s "$root/bin/kun" run --checked trial.kun >vm || { cat vm >&2; exit 1; }
grep -qx OK vm
python3 -I -B - <<'PY'
import sqlite3
db = sqlite3.connect("观测 data.sqlite3")
row, = db.execute("select label,epoch,weight,info,data from birds")
assert row == ("游隼' ; DROP TABLE birds; --\0🐔",1797471691167,-1.25,None,b"\xff\0\xfe"),repr(row)
assert db.execute('pragma integrity_check').fetchone() == ('ok',)
db.close()
PY
mkdir elf
(cd elf; timeout -k 2s 15s ../trial >out || { cat out >&2; exit 1; })
cmp vm elf/out
cmp '观测 data.sqlite3' 'elf/观测 data.sqlite3'
test "$(timeout 15 "$root/bin/kun" run "$root/examples/db-birds.kun")" = '信天翁：5 只'
printf '%s\n' 'PASS: SQLite prepared bindings, typed rows, NULL, SQL isolation, time in milliseconds, transactions, persistence, stale handles, fork guard, VM, ELF and independent sqlite3 reads.'
