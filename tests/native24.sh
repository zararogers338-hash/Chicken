#!/bin/sh
# Run only generated local fixtures. No user cache, paths or external network.
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
export KUN_CACHE_DIR="$tmp/cache"
export KUN_NATIVE_BACKEND=register
cat >"$tmp/count.kun" <<'KUN'
fn main() {
    let total = 0
    let i = 0
    while i < 1000000 {
        total = total + i % 97
        i = i + 1
    }
    println(total)
}
KUN
bin/kun build --opt-stats "$tmp/count.kun" "$tmp/count" 2>"$tmp/stats"
grep -Eq 'CHN3 .*promoted_loops=1 promoted_locals=2' "$tmp/stats"
test "$("$tmp/count")" = 47999055
KUN_NATIVE_BACKEND=legacy bin/kun build -O "$tmp/count.kun" "$tmp/old"
test "$(tail -c4 "$tmp/old")" = CHN2
test "$("$tmp/old")" = 47999055
test "$(tail -c4 "$tmp/count")" = CHN3
# Bad lengths, out-of-table offsets and damaged code all fail before any output.
python3 -I -B - "$tmp/count" <<'PY'
import struct,sys,subprocess
from pathlib import Path
program=Path(sys.argv[1])
raw=program.read_bytes()
cvm,sz,_,magic=struct.unpack("<IIQ4s",raw[-20:])
assert magic==b"CHN3" and (cvm-4)%5==0
body=len(raw)-20-sz
base=body-cvm
count=(cvm-4)//5
assert sz<64*count
for mode in ("cvm","body","length","table","past"):
    buf=bytearray(raw)
    if mode=="cvm": buf[base+5]^=1
    if mode=="body": buf[body+4*count+3]^=1
    if mode=="length": struct.pack_into("<I",buf,len(buf)-16,sz-4)
    if mode in ("table","past"):
        struct.pack_into("<I",buf,body,0 if mode=="table" else sz)
        digest=0xcbf29ce484222325
        for x in buf[base:-20]:
            digest=((digest^x)*0x100000001b3)&0xffffffffffffffff
        struct.pack_into("<Q",buf,len(buf)-12,digest)
    bad=program.with_name(mode)
    bad.write_bytes(buf)
    bad.chmod(0o700)
    p=subprocess.run([bad],capture_output=True,timeout=5)
    assert p.returncode==65 and not p.stdout,(mode,p)
PY
echo 'PASS: compact CHN3, register-promoted locals, CHN2 parity, corruption and bad offsets refused before execution.'

cat >"$tmp/collection.kun" <<'KUN'
fn main() {
    let m = Map<string, int>()
    let l = List<int>()
    let data = array(byte, 3)
    data[0] = byte(65)
    data[2] = byte(66)
    m.put("", 11)
    m.put("A\0B", 29)
    m.put("游隼", 2)
    if !m.remove("游隼") { exit(5) }
    m.put("游隼", 2)
    let i = 0
    while i < 1000 {
        l.push(i)
        i = i + 1
    }
    l.set(999, 41)
    let alias = l
    kfc()
    println(alias.get(999) + 1)
    println(m.get("", 0) + m.get(freeze(data, 3), 0) + m.get("游隼", 0))
    println(alias.pop())
    println(l.len())
    if read() == 120u { println(l.get(999)) }
}
KUN
bin/kun build --checked --opt-stats "$tmp/collection.kun" "$tmp/c" 2>"$tmp/service"
grep -Eq 'collection_sites=[1-9]' "$tmp/service"
bin/kun bytecode -O --checked "$tmp/collection.kun" "$tmp/c.cvm"
seed/egg-system "$tmp/c.cvm" </dev/null >"$tmp/vm"
"$tmp/c" </dev/null >"$tmp/native"
printf '42\n42\n41\n999\n' >"$tmp/expected"
cmp "$tmp/expected" "$tmp/vm"
cmp "$tmp/vm" "$tmp/native"
rc=0; printf x | "$tmp/c" >"$tmp/out" 2>"$tmp/err" || rc=$?
test "$rc" -eq 70
grep -q 'List index out of range' "$tmp/err"
# Exercise all container element types and GC reachability through CHN3 too.
KUN_TEST_REGISTERS=1 sh tests/kun-containers.sh
echo 'PASS: guarded list operations, map probes, bounds fallback, embedded NUL, growth, aliases and KFC in CHN3.'

