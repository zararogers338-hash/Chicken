#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
cat > "$tmp/times.kun" <<'KUN'
import std.datetime
fn num(r: Result<int, string>) -> int {
    match r { Ok(n) => return n, Err(e) => { println(e); exit(70) } }
    return 0
}
fn bad(s: string) {
    match datetime.parse(s) {
        Ok(n) => { println(s); exit(1) }
        Err(_) => { }
    }
}
fn line(ms: int, zone: int) {
    match datetime.format(ms, zone) {
        Err(e) => { println(e); exit(2) }
        Ok(t) => {
            if num(datetime.parse(t)) != ms { exit(3) }
            print(t)
            print(" ")
            println(num(datetime.weekday(ms, zone)))
        }
    }
}
fn main() {
    if datetime.now_ms() < 1 { exit(4) }
    if datetime.is_leap(1900) || !datetime.is_leap(2000) { exit(5) }
    if datetime.days_in_month(2024, 2) != 29 || datetime.days_in_month(2023, 2) != 28 { exit(6) }
    if num(datetime.parse("1970-01-01")) != 0 { exit(7) }
    if num(datetime.parse("1969-12-31T23:59:59.999Z")) != -1 { exit(8) }
    if num(datetime.parse("1970-01-01T00:00:00.1Z")) != 100 { exit(9) }
    if num(datetime.parse("1970-01-01T08:00:00.01+08:00")) != 10 { exit(10) }
    if num(datetime.parse("1969-12-31T23:00:00-01:00")) != 0 { exit(11) }
    bad("0000-01-01")
    bad("1900-02-29")
    bad("2023-02-29")
    bad("2024-02-30")
    bad("2000-04-31")
    bad("1970-01-01T00:00:00")
    bad("1970-01-01T00:00:00.")
    bad("1970-01-01T00:00:00.Z")
    bad("1970-01-01T00:00:00.1234Z")
    bad("1970-01-01T24:00:00Z")
    bad("1970-01-01T12:00:60Z")
    bad("1970-01-01T01:02:03+24:00")
    bad("1970-01-01T01:02:03+00:60")
    bad("0001-01-01T00:00:00+00:01")
    bad("9999-12-31T23:59:59-01:00")
    match datetime.format(0, 1440) { Ok(_) => exit(12), Err(_) => { } }
    match datetime.utc(-9223372036854775808) { Ok(_) => exit(13), Err(_) => { } }
    line(num(datetime.parse("0001-01-01")), 0)
    line(num(datetime.parse("9999-12-31T23:59:59.999Z")), 0)
    line(-1, 0)
    line(0, 345)
    line(num(datetime.parse("2024-02-29T23:59:00Z")), 480)
    let i = 0
    while i < 200 {
        line((i - 100) * 987654321 * 500 + 123, (i * 47 % 1500) - 750)
        i = i + 1
    }
}
KUN
python3 -I -B - > "$tmp/reference" <<'PY'
from datetime import datetime, timedelta
epoch = datetime(1970,1,1)
def line(t,z):
    local=t+timedelta(minutes=z)
    sign='+' if z>0 else '-'
    suffix=f'{sign}{abs(z)//60:02d}:{abs(z)%60:02d}' if z else 'Z'
    print(local.isoformat(timespec='milliseconds')+suffix,local.isoweekday())
line(datetime.min,0)
line(datetime.max,0)
line(epoch-timedelta(milliseconds=1),0)
line(epoch,345)
line(datetime(2024,2,29,23,59),480)
for i in range(200):
    line(epoch+timedelta(milliseconds=(i-100)*987654321*500+123),(i*47%1500)-750)
PY
bin/kun run --checked "$tmp/times.kun" >"$tmp/vm"
bin/kun build "$tmp/times.kun" "$tmp/dates"
"$tmp/dates" >"$tmp/elf"
cmp "$tmp/reference" "$tmp/vm"
cmp "$tmp/reference" "$tmp/elf"
bin/kun run examples/datetime.kun >"$tmp/demo"
grep -Fxq '2024-02-29T16:30:00.125Z' "$tmp/demo"
printf '%s\n' 'PASS: std.datetime invalid input, epoch, leap days, offset boundaries, 205 round trips against independent calendar values.'
