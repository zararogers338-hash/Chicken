#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
root=$PWD
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
trap 'exit 1' HUP INT TERM
export KUN_CACHE_DIR="$d/cache"
bin/kun build -O examples/stream.kun "$d/demo"
printf '记录数 3\n观测总数 10\n' >"$d/demo-out"
"$d/demo" >"$d/observed"
cmp "$d/demo-out" "$d/observed"
cd "$d"
python3 -I -B - <<'PY'
import json
from pathlib import Path
p=Path('mixed 行.jsonl')
a={"a/b":[{"~n":-12,"鸟":'🐔,]\0"'}]}
p.write_bytes((json.dumps(a,ensure_ascii=False)+'\r\n'+json.dumps({"a/b":[{"~n":54}]})).encode())
Path('array.json').write_text('[\n'+json.dumps(a,indent=2)+', \n {"a/b":[{"~n":54}]} ]  \n',encoding='utf8')
Path('numbers.json').write_text('[1,2,-7,0,3]')
Path('empty.json').write_text('[ ]')
Path('empty').write_bytes(b'')
Path('counts.csv').write_bytes(b'\xef\xbb\xbfname,n\r\n"x,\r\n""y""",3\r\n"b",5\nc,-2')
Path('empty.csv').write_bytes(b',,""\n')
Path('bad.csv').write_bytes(b'one,1\n"no')
Path('badnum.csv').write_bytes(b'one,1\ntwo,12a')
Path('split.csv').write_bytes(b'A,1\n'+b'x'*65530+'鹏,7\n'.encode())
Path('limit.jsonl').write_bytes(b'{"n":1}'+b' '*65529+b'\r\n'+b'{"n":2}')
Path('large.jsonl').write_bytes(b'{"n":1}'+b' '*65530+b'\n')
Path('aligned.jsonl').write_bytes(b'{"n":1}'+b' '*18+b'\n'+b' '*65503+'{"x":"白鹭","n":41}\n'.encode())
Path('overflow').write_text('9223372036854775807\n1\n')
Path('neg').write_text('-9223372036854775808\n')
Path('wrong').write_text('{"n":2}\n{"n": 1.2}')
Path('blank').write_text('{"n":2}\n\n')
for i,text in enumerate(['[1,]','[1','[1 2]','[1]tail','[,1]','[{"x":1,"x":2}]']):
    Path('bad'+str(i)).write_text(text)
Path('invalid').write_bytes(b'{"n":2,"other":"\xff"}')
PY
cat > main.kun <<'KUN'
import std.dataset
import std.json
import std.string
fn num(r: Result<int,string>) -> int {
    match r { Ok(n) => return n, Err(e) => { println(e); exit(61) } }
    return 0
}
fn val(r: Result<string,string>) -> string {
    match r { Ok(s) => return s, Err(e) => { println(e); exit(62) } }
    return ""
}
fn bad(r: Result<int,string>) {
    match r { Ok(_) => exit(63), Err(why) => { if len(why) < 1 { exit(64) } } }
}
fn test(h: int) {
    if h < 1 { exit(65) }
    if dataset.next(h) != 1 || dataset.count(h) != 1 { exit(66) }
    let path = "/a~1b/0/~0n"
    if num(dataset.int(h,path)) != -12 { exit(67) }
    if val(dataset.text(h, "/a~1b/0/鸟")) != "🐔,]\0\"" { exit(68) }
    bad(dataset.int(h,"/missing"))
    bad(dataset.int(h,"not/a/path"))
    if val(dataset.raw(h,path)) != "-12" { exit(69) }
    if num(dataset.sum_int(h,path)) != 54 { exit(70) }
    if dataset.next(h) != 0 || dataset.count(h) != 2 { exit(71) }
    if dataset.close(h) != 0 || dataset.close(h) >= 0 { exit(72) }
    if dataset.next(h) >= 0 { exit(73) }
}
fn sum(path: string, key: string, n: int) {
    let h = dataset.open(path)
    if num(dataset.sum_int(h,key)) != n { exit(74) }
    dataset.close(h)
}
fn reject(path: string, key: string) {
    let h = dataset.open(path)
    bad(dataset.sum_int(h,key))
    if dataset.next(h) >= 0 { exit(75) }
    dataset.close(h)
}
fn main() {
    test(dataset.open("mixed 行.jsonl"))
    test(dataset.open_array("array.json"))
    let nums = dataset.open_array("numbers.json")
    if num(dataset.sum_int(nums,"")) != -1 { exit(76) }
    dataset.close(nums)
    let empty = dataset.open_array("empty.json")
    bad(dataset.sum_int(empty,"/~"))
    if num(dataset.sum_int(empty,"")) != 0 { exit(77) }
    dataset.close(empty)
    sum("limit.jsonl","/n",3)
    sum("aligned.jsonl","/n",42)
    sum("empty","",0)
    sum("neg","",-9223372036854775808)
    reject("large.jsonl","/n")
    reject("overflow","")
    reject("blank","/n")
    reject("wrong","/n")
    reject("invalid","/n")
    let j = 0
    while j < 6 {
        let file = string.concat("bad",string.from_int(j))
        let f = dataset.open_array(file)
        bad(dataset.sum_int(f,""))
        dataset.close(f)
        j = j + 1
    }
    let csv = dataset.open_csv("counts.csv")
    if dataset.next(csv) != 1 || dataset.columns(csv) != 2 || val(dataset.cell(csv,0)) != "name" { exit(78) }
    let pending = array(byte,8)
    if dataset_call(87,csv,pending) != 4 { exit(90) }
    if val(json.select_text("{\"a\":\"test\"}","/a")) != "test" { exit(91) }
    if dataset_call(86,csv,pending) >= 0 { exit(92) }
    if dataset.next(csv) != 1 || val(dataset.cell(csv,0)) != "x,\r\n\"y\"" { exit(79) }
    if num(dataset.sum_column(csv,1)) != 3 || dataset.count(csv) != 4 { exit(80) }
    dataset.close(csv)
    let blank = dataset.open_csv("empty.csv")
    if dataset.next(blank) != 1 || dataset.columns(blank) != 3 || val(dataset.cell(blank,2)) != "" { exit(81) }
    dataset.close(blank)
    let wide = dataset.open_csv("split.csv")
    if num(dataset.sum_column(wide,1)) != 8 { exit(82) }
    dataset.close(wide)
    let malformed = dataset.open_csv("bad.csv")
    bad(dataset.sum_column(malformed,1))
    dataset.close(malformed)
    let malformed2 = dataset.open_csv("badnum.csv")
    bad(dataset.sum_column(malformed2,1))
    dataset.close(malformed2)
    if dataset.open("missing") >= 0 || dataset.open(".") >= 0 { exit(83) }
    let doc = "{\"a/b\":[{\"~n\":42,\"k\":\"鸡\\u0000\"}]}"
    if num(json.select_int(doc,"/a~1b/0/~0n")) != 42 { exit(84) }
    if val(json.select_text(doc,"/a~1b/0/k")) != "鸡\0" { exit(85) }
    if val(json.select_raw(doc,"/a~1b/0/~0n")) != "42" { exit(86) }
    bad(json.select_int(doc,"/a~1b/01"))
    bad(json.select_int("{\"v\":1,\"invalid\":]}", "/v"))
    bad(json.select_int("3.5",""))
    let handles = array(int,16)
    j = 0
    while j < 16 {
        handles[j] = dataset.open("empty")
        if handles[j] < 1 { exit(87) }
        j = j + 1
    }
    if dataset.open("empty") >= 0 { exit(88) }
    j = 0
    while j < 16 {
        if dataset.close(handles[j]) < 0 { exit(89) }
        j = j + 1
    }
    println("OK")
}
KUN
"$root/bin/kun" run --checked main.kun >vm || { status=$?; cat vm >&2; echo "failed $status" >&2; exit "$status"; }
grep -Fxq OK vm
"$root/bin/kun" build --checked -O main.kun app
./app >native
cmp vm native
echo 'PASS: streaming JSON Lines, multiline arrays, CSV quoting and UTF-8 split boundaries, 64 KiB records, strict pointers, mixed reads, limits, overflow, error and close paths.'

