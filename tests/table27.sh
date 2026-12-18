#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
root=$PWD
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
trap 'exit 1' HUP INT TERM
export KUN_CACHE_DIR="$d/cache"
bin/kun run examples/table.kun >"$d/observed"
printf '海滨 5\n湖心 4\n合计 9.0\n' >"$d/expected"
cmp "$d/expected" "$d/observed"
cd "$d"
python3 -I -B - <<'PY'
from pathlib import Path
p=Path("站点.csv")
p.write_bytes(('站点,值,note\r\n海滨,3.25,"a,\r\n""b"""\r\n湖心,-1e1,plain\n'
               '海滨,2.75,ok\n湖心,0.5,with\0zero').encode('utf-8-sig'))
Path("link.csv").symlink_to(p)
Path("split.csv").write_bytes(b'key,value\n'+b'x'*65524+'鹏,7\n'.encode())
Path("bad.csv").write_bytes(b'x,y\nok,\xff\n')
Path("large.csv").write_bytes(b'name\n'+b'x'*65537)
Path("limit.csv").write_bytes(b'name\n'+b'x'*65536+b'\n')
Path("many.csv").write_text('x,y\n'+''.join(f'{i%257},{i}\n' for i in range(50000)))
Path("wide.csv").write_text(','.join('x'+str(i) for i in range(257)))
PY
cat >main.kun <<'KUN'
import std.table
import std.num
import std.dataset

fn text_at(r: Result<string, string>) -> string {
    match r {
        Ok(x) => return x
        Err(e) => { println(e); exit(61) }
    }
    return ""
}
fn number_at(r: Result<float, string>) -> float {
    match r {
        Ok(x) => return x
        Err(e) => { println(e); exit(62) }
    }
    return 0.0
}
fn invalid_text(r: Result<string, string>) {
    match r {
        Ok(_) => exit(63)
        Err(e) => { if len(e) < 1 { exit(64) } }
    }
}
fn invalid_value(r: Result<float, string>) {
    match r {
        Ok(_) => exit(65)
        Err(e) => { if len(e) < 1 { exit(66) } }
    }
}
fn invalid_id(h: int) {
    if h >= 0 || len(table.error()) == 0 { exit(67) }
}
fn done(h: int) {
    if table.close(h) != 0 { println(table.error()); exit(68) }
}
fn inspect() {
    let h = table.read_csv("站点.csv")
    if table.rows(h) != 4 || table.columns(h) != 3 { exit(70) }
    if text_at(table.name(h, 1)) != "值" { exit(71) }
    if text_at(table.cell(h, 0, "note")) != "a,\r\n\"b\"" { exit(72) }
    if text_at(table.cell(h, 3, "note")) != "with\0zero" { exit(73) }
    if number_at(table.value(h, 1, "值")) != -10.0 { exit(74) }
    if number_at(table.min(h,"值")) != -10.0 || number_at(table.max(h,"值")) != 3.25 { exit(75) }
    if number_at(table.sum(h,"值")) != -3.5 || number_at(table.mean(h,"值")) != -0.875 { exit(76) }
    invalid_text(table.cell(h, 4, "值"))
    invalid_text(table.name(h, -1))
    invalid_text(table.name(h, 3))
    invalid_value(table.value(h,0,"missing"))
    invalid_value(table.value(h,0,"站点"))
    invalid_id(table.where(h, "unknown", "x"))
    invalid_id(table.group_sum(h,"值","值"))
    invalid_id(table.group_sum(h,"站点","note"))
    invalid_id(table.column(h,"note"))
    let picked = table.where(h, "站点", "海滨")
    let positive = table.filter_ge(h, "值", 2.75)
    let kept = table.filter_ge(h, "值", -10.0)
    let groups = table.group_sum(h, "站点", "值")
    let means = table.group_mean(h, "站点", "值")
    let counts = table.group_count(h, "站点")
    let empty = table.where(h, "站点", "absent")
    let v = table.column(h,"值")
    if v < 1 { println(table.error()); exit(77) }
    done(h)
    invalid_id(table.close(h))
    invalid_id(table.rows(h))
    invalid_id(table.rows(v))
    if num.rows(h) >= 0 || num.rows(v) != 4 || num.cols(v) != 1 { exit(78) }
    if number_at(num.get(v, 2, 0)) != 2.75 || number_at(num.sum(v)) != -3.5 { exit(79) }
    if num.close(v) != 0 { exit(80) }
    if table.rows(picked) != 2 || table.rows(positive) != 2 || table.rows(kept) != 4 { exit(81) }
    if text_at(table.cell(positive, 1, "值")) != "2.75" { exit(82) }
    if table.rows(groups) != 2 || table.columns(groups) != 2 { exit(83) }
    if text_at(table.cell(groups, 0, "站点")) != "海滨" || number_at(table.value(groups, 1, "值")) != -9.5 { exit(84) }
    if number_at(table.value(means, 0, "值")) != 3.0 || number_at(table.value(counts, 1, "count")) != 2.0 { exit(85) }
    if table.rows(empty) != 0 || table.columns(empty) != 3 || number_at(table.sum(empty,"值")) != 0.0 { exit(86) }
    invalid_value(table.mean(empty, "值"))
    invalid_id(table.column(empty,"值"))
    done(picked)
    done(positive)
    done(kept)
    done(groups)
    done(means)
    done(counts)
    done(empty)
}
fn failures() {
    invalid_id(table.read_csv("link.csv"))
    invalid_id(table.read_csv("."))
    invalid_id(table.read_csv("large.csv"))
    invalid_id(table.read_csv("wide.csv"))
    invalid_id(table.read_csv("bad.csv"))
    invalid_id(table.parse_csv(""))
    invalid_id(table.parse_csv("x,x\n1,2"))
    invalid_id(table.parse_csv("x,\na,b"))
    invalid_id(table.parse_csv("x,y\n1"))
    invalid_id(table.parse_csv("x\n1,2"))
    invalid_id(table.parse_csv("x,y\n\"unterminated,0"))
    let bad = table.parse_csv("x\nnan\n-inf\n0x1p1\n1e309\n2a\n\n 4")
    if table.rows(bad) != 7 { exit(90) }
    let i = 0
    while i < table.rows(bad) {
        invalid_value(table.value(bad,i,"x"))
        i = i + 1
    }
    done(bad)
    let excess = table.parse_csv("x,y\na,1e308\na,1e308")
    invalid_value(table.sum(excess,"y"))
    invalid_id(table.group_mean(excess,"x","y"))
    done(excess)
}
fn sizes() {
    let active = dataset.open_csv("站点.csv")
    if dataset.next(active) != 1 { exit(91) }
    let h = table.read_csv("split.csv")
    if len(text_at(table.cell(h,0,"key"))) != 65527 { exit(92) }
    done(h)
    if dataset.next(active) != 1 || text_at(dataset.cell(active, 0)) != "海滨" { exit(93) }
    dataset.close(active)
    let edge = table.read_csv("limit.csv")
    if len(text_at(table.cell(edge,0,"name"))) != 65536 { exit(94) }
    done(edge)
    let many = table.read_csv("many.csv")
    let sums = table.group_sum(many, "x", "y")
    done(many)
    if table.rows(sums) != 257 || number_at(table.sum(sums,"y")) != 1249975000.0 { exit(95) }
    done(sums)
    let slots = array(int, 64)
    let i = 0
    while i < 64 {
        slots[i] = table.parse_csv("count\n01\n1\n1")
        if slots[i] < 1 { exit(96) }
        i = i + 1
    }
    invalid_id(table.parse_csv("a,b"))
    done(slots[63])
    let counts = table.group_count(slots[0], "count")
    if table.rows(counts) != 2 || text_at(table.cell(counts,1,"_count")) != "2" { exit(97) }
    invalid_id(table.close(slots[63]))
    done(counts)
    i = 0
    while i < 63 {
        done(slots[i])
        i = i + 1
    }
}
fn main() {
    inspect()
    failures()
    sizes()
    println("OK")
}
KUN
"$root/bin/kun" run --checked main.kun >vm || { status=$?; cat vm >&2; echo "failed $status" >&2; exit "$status"; }
grep -Fxq OK vm
"$root/bin/kun" build --checked -O main.kun app
./app >native
cmp vm native
echo 'PASS: named CSV tables, UTF-8 and quoting, strict decimals, stable groups, filters, reductions, numeric export, reader isolation, limits and stale handles.'
