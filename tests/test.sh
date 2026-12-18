#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export LC_ALL=C
./reproduce.sh
fail(){ printf 'FAIL: %s\n' "$*" >&2; exit 1; }
check(){ [ "$1" = "$2" ] || fail "$3: expected $1; got $2"; }
reject_compile(){
  rm -f obj/reject.cvm
  rc=0; bin/chickenc <"$1" >obj/reject.cvm 2>obj/reject.log || rc=$?
  check 65 "$rc" "compiler rejects $1"
  [ ! -s obj/reject.cvm ] || fail 'partial compiler output after error'
}
for n in compiler pack feed interpreter; do
  bin/chicken-feed <"view/$n.feed" >"obj/$n.from-view.ch"
  bin/chickenc <"obj/$n.from-view.ch" >"obj/$n.from-view.cvm"
  bin/chickenc <"src/$n.ch" >"obj/$n.canonical.cvm"
  cmp "obj/$n.from-view.cvm" "obj/$n.canonical.cvm"
done
for n in gcd factorial utf8-echo classic classic-utf8 two-counter snake; do
  bin/chicken-feed <"view/$n.feed" >"obj/$n.from-view.ch"
  bin/chickenc <"obj/$n.from-view.ch" >"obj/$n.from-view.cvm"
  bin/chickenc <"examples/$n.ch" >"obj/$n.cvm"
  cmp "obj/$n.from-view.cvm" "obj/$n.cvm"
done
check 21 "$(seed/egg obj/gcd.cvm)" Euclid
check 479001600 "$(seed/egg obj/factorial.cvm)" recursion
check 3 "$(seed/egg obj/classic.cvm)" 'classic transfer'
printf '鸡\000🏀\n' >obj/input
seed/egg obj/utf8-echo.cvm <obj/input >obj/output
cmp obj/input obj/output
printf '🐔' >obj/input
seed/egg obj/classic-utf8.cvm <obj/input >obj/output
cmp obj/input obj/output
for n in gcd factorial classic classic-utf8 utf8-echo; do
  seed/egg "obj/$n.cvm" <obj/input >obj/direct
  bin/chicken-interpreter 9<"obj/$n.cvm" <obj/input >obj/nested
  cmp obj/direct obj/nested
done
bin/chicken-pack 3<seed/egg <obj/gcd.cvm >obj/gcd
chmod +x obj/gcd
check 21 "$(obj/gcd)" 'standalone ELF'
i=0
while [ "$i" -le 8 ]; do
  j=0
  while [ "$j" -le 8 ]; do
    printf "\\$(printf '%03o' "$i")\\$(printf '%03o' "$j")" >obj/input
    check "$((i+j))" "$(seed/egg obj/two-counter.cvm <obj/input)" "counter transfer $i+$j"
    j=$((j+1))
  done
  i=$((i+1))
done
printf '🐓🐓\n🐔🐤\n' >obj/open.ch; reject_compile obj/open.ch
printf '🐔🏀\n' >obj/close.ch; reject_compile obj/close.ch
printf '🐓🐓\n🐓🐓️\n' >obj/variation.ch; reject_compile obj/variation.ch
grep -q '2:1' obj/reject.log
printf '🐓🐓🐓🐓\n' >obj/joined.ch; reject_compile obj/joined.ch
printf 'penguin\n' >obj/letters.ch; reject_compile obj/letters.ch
printf 'JMP missing\n' | bin/chicken-feed >obj/unbound.ch; reject_compile obj/unbound.ch
grep -q '9 at 1:1' obj/reject.log
printf 'LABEL twice\nLABEL twice\n' | bin/chicken-feed >obj/duplicate.ch; reject_compile obj/duplicate.ch
printf 'LIT 4294967296\n' >obj/invalid.feed
rc=0; bin/chicken-feed <obj/invalid.feed >obj/o 2>/dev/null || rc=$?
check 65 "$rc" 'readable operand range'
printf 'LIT 1\nLIT 0\nDIV\n' | bin/chicken-feed | bin/chickenc >obj/fault.cvm
rc=0; seed/egg obj/fault.cvm >obj/o 2>/dev/null || rc=$?; check 70 "$rc" 'division by zero'
printf 'LIT 4294967295\nGET\n' | bin/chicken-feed | bin/chickenc >obj/fault.cvm
rc=0; seed/egg obj/fault.cvm >obj/o 2>/dev/null || rc=$?; check 70 "$rc" 'invalid memory'
printf 'LIT 97\nHALTV\n' | bin/chicken-feed | bin/chickenc >obj/status.cvm
rc=0; bin/chicken-interpreter 9<obj/status.cvm >obj/o 2>/dev/null || rc=$?; check 97 "$rc" 'nested exit status'
printf 'CHV1\034\377\377\377\377' >obj/bad.cvm
rc=0; seed/egg obj/bad.cvm >obj/o 2>/dev/null || rc=$?; check 65 "$rc" 'invalid jump'
printf 'ssaa\nr.........rq\n' >obj/keys
bin/creator-eater <obj/keys >obj/snake-run
bin/creator-eater <obj/keys >obj/snake-replay
cmp obj/snake-run obj/snake-replay
grep -q '^SCORE 1$' obj/snake-run
grep -q '^CRASH\.' obj/snake-run
check 'SCORE 0' "$(grep '^SCORE ' obj/snake-run | tail -n1)" 'Snake resets score'
seed/egg obj/snake.cvm <obj/keys >obj/snake-vm
cmp obj/snake-run obj/snake-vm
printf '%s\n' 'PASS: 81 counter cases, classic Unicode, binary echo, recursion, symbolic labels, duplicate/undefined/UTF-8 errors, runtime protection, standalone and nested parity, Snake replay.'
for n in gcd factorial classic classic-utf8 utf8-echo snake; do
    bin/chicken-native 3<seed/egg <"obj/$n.cvm" >"obj/$n.native"
    chmod +x "obj/$n.native"
    seed/egg "obj/$n.cvm" <obj/keys >obj/baseline
    env -i "PWD=$PWD" "$PWD/obj/$n.native" <obj/keys >obj/lowered
    cmp obj/lowered obj/baseline
done
sed '1d' examples/classic.ch >obj/classic-edit.ch
bin/chickenc <obj/classic-edit.ch >obj/classic-edit.cvm
bin/chicken-native 3<seed/egg <obj/classic-edit.cvm >obj/classic-edit.native
chmod +x obj/classic-edit.native
check 2 "$(obj/classic-edit.native)" 'native source edit 3 -> 2'
printf 'ADD\n' | bin/chicken-feed | bin/chickenc >obj/add-fault.cvm
bin/chicken-native 3<seed/egg <obj/add-fault.cvm >obj/add-fault.native
chmod +x obj/add-fault.native
rc=0; obj/add-fault.native >obj/o 2>/dev/null || rc=$?
check 70 "$rc" 'native arithmetic stack underflow'
bin/chicken-feed <view/native.feed >obj/native.from-view.ch
bin/chickenc <obj/native.from-view.ch >obj/native.from-view.cvm
cmp obj/native.from-view.cvm obj/native.cvm
printf '%s\n' 'PASS: native/model parity for six apps, no environment needed, source edit changes output, native underflow traps, backend reproducibility.'
for n in coop-encode coop-decode coop-test; do
    bin/chicken-feed <"view/$n.feed" >"obj/$n.from-view.ch"
    bin/chickenc <"obj/$n.from-view.ch" >"obj/$n.from-view.cvm"
    cmp "obj/$n.from-view.cvm" "obj/$n.cvm"
done
check '24 60 48' "$(bin/chicken-coop-test)" 'all 256 codeword/error patterns'
printf '🐓\000🏀\n' >obj/ecc-input
bin/chicken-coop-encode <obj/ecc-input >obj/ecc-coded
bin/chicken-coop-decode <obj/ecc-coded >obj/ecc-decoded
cmp obj/ecc-input obj/ecc-decoded
printf '\001\000\000\000' | bin/chicken-coop-decode >obj/ecc-one
check 0 "$(od -An -tu1 obj/ecc-one | tr -d ' ')" 'single-bit correction'
rc=0; printf '\003\000\000\000' | bin/chicken-coop-decode >obj/ecc-bad 2>/dev/null || rc=$?
check 65 "$rc" 'two-bit rejection'
printf '%s\n' 'PASS: Coop all 256 cases, round trip, single-bit repair, double-bit rejection.'
cat view/aviary-tests.feed view/aviary.feed | bin/chicken-feed | bin/chickenc >obj/aviary-from-view.cvm
cmp obj/aviary-tests.cvm obj/aviary-from-view.cvm
check 1 "$(seed/egg obj/aviary-tests.cvm)" 'VM aviary'
check 1 "$(bin/chicken-aviary-test)" 'native aviary'
check 1 "$(bin/chicken-interpreter 9<obj/aviary-tests.cvm)" 'nested aviary'
printf '%s\n' 'PASS: role rules, parental snapshots, conflict-mask atomicity, generation handles, weak expiry and cyclic KFC in all three engines.'
for n in window-snake window-snake-replay; do
    bin/chicken-feed <"view/$n.feed" | bin/chickenc >"obj/$n.from-view.cvm"
    bin/chickenc <"examples/$n.ch" >"obj/$n.cvm"
    cmp "obj/$n.from-view.cvm" "obj/$n.cvm"
done
if command -v ldd >/dev/null 2>&1 && ldd seed/egg-window 2>/dev/null | grep -q 'libSDL2.*not found'; then
    printf '%s\n' 'SKIP: optional SDL2 runtime not present.'
else
    bin/chicken-native 3<seed/egg-window <obj/window-snake-replay.cvm >obj/window-replay
    chmod +x obj/window-replay
    SDL_VIDEODRIVER=dummy obj/window-replay <obj/keys >obj/frame-native
    SDL_VIDEODRIVER=dummy seed/egg-window obj/window-snake-replay.cvm <obj/keys >obj/frame-bytecode
    cmp obj/frame-native obj/frame-bytecode
    check 16 "$(wc -l <obj/frame-native | tr -d ' ')" 'full graphics replay'
    check "$(head -n 1 obj/frame-native)" "$(tail -n 1 obj/frame-native)" 'reset restores exact frame'
    check 14 "$(sort -u obj/frame-native | wc -l | tr -d ' ')" 'unique frames from actual movement'
    printf '%s\n' 'PASS: SDL dummy 640x480 frame submission, identical native/VM replay hashes, exact reset.'
fi
for n in high high-encode; do
    bin/chicken-feed <"view/$n.feed" | bin/chickenc >"obj/$n.from-view.cvm"
    cmp "obj/$n.from-view.cvm" "obj/$n.cvm"
done
for n in factorial-high arrays-high array-fault-high math-lib import-main; do
    bin/chicken-high-encode <"examples/$n.chh" >"obj/$n.chh4"
    cmp "obj/$n.chh4" "examples/$n.chh4"
    bin/chicken-high-encode <"obj/$n.chh4" >"obj/$n.roundtrip.chh4"
    cmp "obj/$n.chh4" "obj/$n.roundtrip.chh4"
done
for n in factorial-high arrays-high array-fault-high; do
    bin/chicken-high <"examples/$n.chh" >"obj/$n.readable.feed"
    bin/chicken-high <"examples/$n.chh4" >"obj/$n.pure.feed"
    cmp "obj/$n.readable.feed" "obj/$n.pure.feed"
    bin/chicken-feed <"obj/$n.pure.feed" | bin/chickenc >"obj/$n.cvm"
    bin/chicken-native 3<seed/egg <"obj/$n.cvm" >"obj/$n.native"
    chmod +x "obj/$n.native"
done
check 479001600 "$(obj/factorial-high.native)" 'high-level recursive call frames'
check 30 "$(obj/arrays-high.native)" 'high-level array/while'
check 30 "$(bin/chicken-interpreter 9<obj/arrays-high.cvm)" 'high-level through nested interpreter'
rc=0; obj/array-fault-high.native 2>obj/bounds.log || rc=$?; check 70 "$rc" 'high-level bounds'
cat examples/math-lib.chh4 examples/import-main.chh4 | bin/chicken-high >obj/split.feed
bin/chicken-feed <obj/split.feed | bin/chickenc >obj/split.cvm
check 42 "$(seed/egg obj/split.cvm)" 'split project'
cat examples/factorial-high.chh4 examples/factorial-high.chh >obj/mixed.chh4
rc=0; bin/chicken-high <obj/mixed.chh4 >obj/o 2>/dev/null || rc=$?
check 65 "$rc" 'mixed high lexical forms'
printf '(fn f (a) (return a)) (fn main () (print (call f)))\n' >obj/high-bad
rc=0; bin/chicken-high <obj/high-bad >obj/o 2>/dev/null || rc=$?; check 65 "$rc" 'high wrong arity'
printf '(fn main () (print y))\n' >obj/high-bad
rc=0; bin/chicken-high <obj/high-bad >obj/o 2>/dev/null || rc=$?; check 65 "$rc" 'high undefined local'
printf '%s\n' 'PASS: high-level canonical four-glyph tokens, recursion with local frames, arrays/if/while, separate-file linking, native and nested outputs, syntax/type-boundary checks.'
bin/chicken-high-encode <examples/aviary-high.chh >obj/aviary-high.chh4
cmp obj/aviary-high.chh4 examples/aviary-high.chh4
bin/chicken-high <examples/aviary-high.chh4 >obj/aviary-high.feed
cat obj/aviary-high.feed view/aviary.feed | bin/chicken-feed | bin/chickenc >obj/aviary-high.cvm
bin/chicken-build high examples/aviary-high.chh4 obj/ch-aviary-high
printf '100\n5\n4\n1\n' >obj/expect-aviary
seed/egg obj/aviary-high.cvm >obj/aviary-direct
bin/chicken-interpreter 9<obj/aviary-high.cvm >obj/aviary-nested
obj/ch-aviary-high >obj/aviary-native
for n in direct nested native; do cmp obj/expect-aviary "obj/aviary-$n"; done
printf '%s\n' 'PASS: HCL annotated roots survive recursive KFC; child/root frames collected correctly in VM, nested VM and native modes.'
seed/egg --trace obj/gcd.cvm >obj/trace.stdout 2>obj/trace.tsv
check 21 "$(cat obj/trace.stdout)" 'Trace keeps stdout'
bin/chicken-map <examples/gcd.ch >obj/gcd.map.tsv
check "$(printf '0\t16\t0')" "$(head -n1 obj/trace.tsv)" 'Trace first record'
check "$(printf '0\t1\t1')" "$(head -n1 obj/gcd.map.tsv)" 'Source map first record'
bin/chicken-feed <view/map.feed | bin/chickenc >obj/map.from-view.cvm
cmp obj/map.from-view.cvm obj/map.cvm
printf '%s\n' 'PASS: PC/opcode/depth/top trace and PC/source byte-position map.'
for n in files-high text-high; do
    bin/chicken-high-encode <"examples/$n.chh" >"obj/$n.chh4"
    cmp "obj/$n.chh4" "examples/$n.chh4"
    bin/chicken-high <"obj/$n.chh4" >"obj/$n.feed"
    bin/chicken-high <"examples/$n.chh" >"obj/$n.txt.feed"
    cmp "obj/$n.feed" "obj/$n.txt.feed"
    cat "obj/$n.feed" view/aviary.feed | bin/chicken-feed | bin/chickenc >"obj/$n.cvm"
    bin/chicken-build high "obj/$n.chh4" "obj/$n.native"
done
printf '三只鸡🏀\n"转义"\\\000' >obj/bytes.expected
obj/text-high.native >obj/bytes.actual
cmp obj/bytes.expected obj/bytes.actual
tmp_files=$(mktemp -d)
trap 'rm -rf -- "$tmp_files"' EXIT HUP INT TERM
for n in vm nested native; do
    mkdir "$tmp_files/$n"
    printf '🐔\nxy\n' >"$tmp_files/$n/input.txt"
done
prj="$PWD"
(cd "$tmp_files/vm" && "$prj/seed/egg" "$prj/obj/files-high.cvm" >/dev/null)
(cd "$tmp_files/nested" && "$prj/bin/chicken-interpreter" 9<"$prj/obj/files-high.cvm" >/dev/null)
(cd "$tmp_files/native" && "$prj/obj/files-high.native" >/dev/null)
printf '8\n2\n' >"$tmp_files/expected"
for n in vm nested native; do cmp "$tmp_files/expected" "$tmp_files/$n/report.txt"; done
rc=0; (cd "$tmp_files/native" && "$prj/obj/files-high.native" >/dev/null) || rc=$?
check 73 "$rc" 'exclusive create refuses overwrite'
cmp "$tmp_files/expected" "$tmp_files/native/report.txt"
rc=0; (cd "$tmp_files" && "$prj/obj/files-high.native" >/dev/null) || rc=$?
check 66 "$rc" 'missing input gets explicit failure'
printf '%s\n' 'PASS: UTF-8/escaped-NUL literals, VM/nested/native file processing, missing-input status and no overwrite.'
bin/chicken-high-encode <examples/copy-high.chh >obj/copy-high.chh4
cmp examples/copy-high.chh4 obj/copy-high.chh4
bin/chicken-build high examples/copy-high.chh4 obj/copy-high.native
mkdir "$tmp_files/media"
(cd "$tmp_files/media" && "$prj/bin/chicken-raw-fixture")
check 1843200 "$(wc -c <"$tmp_files/media/video.rgb" | tr -d ' ')" 'two raw frame byte count'
cp "$tmp_files/media/video.rgb" "$tmp_files/media/input.bin"
(cd "$tmp_files/media" && "$prj/obj/copy-high.native" && cmp input.bin copy.bin)
bin/chickenc <examples/raw-video-replay.ch >obj/raw-video-replay.cvm
bin/chicken-native 3<seed/egg-window <obj/raw-video-replay.cvm >obj/raw-video-replay.native
chmod +x obj/raw-video-replay.native
if command -v ldd >/dev/null 2>&1 && ldd seed/egg-window 2>/dev/null | grep -q 'libSDL2.*not found'; then
    printf '%s\n' 'SKIP: optional SDL2 runtime not present for RGB24 playback.'
else
    (cd "$tmp_files/media" && SDL_VIDEODRIVER=dummy "$prj/obj/raw-video-replay.native" >native.hash)
    (cd "$tmp_files/media" && SDL_VIDEODRIVER=dummy "$prj/seed/egg-window" "$prj/obj/raw-video-replay.cvm" >bytecode.hash)
    printf '11428513737826829093\n8967578762630890277\n' >"$tmp_files/media/expected.hash"
    cmp "$tmp_files/media/expected.hash" "$tmp_files/media/native.hash"
    cmp "$tmp_files/media/native.hash" "$tmp_files/media/bytecode.hash"
    printf 'x' >>"$tmp_files/media/video.rgb"
    rc=0; (cd "$tmp_files/media" && SDL_VIDEODRIVER=dummy "$prj/obj/raw-video-replay.native" >/dev/null) || rc=$?
    check 65 "$rc" 'truncated stream does not present partial frame'
    printf '%s\n' 'PASS: 1,843,200-byte raw media generation/copy, two exact RGB24 frame hashes and truncated-frame rejection.'
fi
for n in object link; do
    bin/chicken-feed <"view/$n.feed" | bin/chickenc >"obj/$n.from-view.cvm"
    cmp "obj/$n.from-view.cvm" "obj/$n.cvm"
done
for n in link-main link-math; do
    bin/chicken-feed <"view/$n.feed" >"obj/$n.ch"
    cmp "obj/$n.ch" "examples/$n.ch"
    bin/chicken-build object-core "examples/$n.ch" "obj/$n.cho"
done
cat obj/link-main.cho obj/link-math.cho | bin/chicken-link >obj/core-linked.cvm
check 42 "$(seed/egg obj/core-linked.cvm)" 'core separate compilation; local and global relocation'
rc=0; bin/chicken-link <obj/link-main.cho >obj/link-bad 2>obj/link.log || rc=$?
check 65 "$rc" 'missing export'
check 'LINK 3' "$(cat obj/link.log)" 'missing symbol error'
if [ -s obj/link-bad ]; then fail 'unresolved object emitted bytecode'; fi
cat obj/link-main.cho obj/link-math.cho obj/link-math.cho >obj/link-duplicate
rc=0; bin/chicken-link <obj/link-duplicate >obj/link-bad 2>obj/link.log || rc=$?
check 65 "$rc" 'duplicate export'
check 'LINK 2' "$(cat obj/link.log)" 'duplicate symbol error'
head -c 13 obj/link-math.cho >obj/link-trunc
rc=0; bin/chicken-link <obj/link-trunc >obj/link-bad 2>/dev/null || rc=$?
check 65 "$rc" 'truncated object'
for n in linked-main linked-math; do
    bin/chicken-high-encode <"examples/$n.chh" >"obj/$n.chh4"
    cmp "obj/$n.chh4" "examples/$n.chh4"
    bin/chicken-build object-high "examples/$n.chh4" "obj/$n.cho"
done
cp obj/linked-main.cho obj/main-first.cho
cat obj/linked-main.cho obj/linked-math.cho | bin/chicken-link >obj/high-linked.cvm
bin/chicken-native 3<seed/egg <obj/high-linked.cvm >obj/high-linked
chmod +x obj/high-linked
check 42 "$(obj/high-linked)" 'standalone native linked HCL'
sed 's/(+ n n)/(* n 3)/' examples/linked-math.chh >obj/linked-math-v2.chh
bin/chicken-build object-high obj/linked-math-v2.chh obj/linked-math-v2.cho
cat obj/linked-main.cho obj/linked-math-v2.cho | bin/chicken-link >obj/high-linked-v2.cvm
check 63 "$(seed/egg obj/high-linked-v2.cvm)" 'only replacing the library changes result'
cmp obj/main-first.cho obj/linked-main.cho
sed 's/(extern double 17 1)/(extern double 17 2)/; s/(call double 21)/(call double 21 12)/' examples/linked-main.chh >obj/wrong-arity.chh
bin/chicken-build object-high obj/wrong-arity.chh obj/wrong-arity.cho
cat obj/wrong-arity.cho obj/linked-math.cho >obj/high-arity-fail
rc=0; bin/chicken-link <obj/high-arity-fail >obj/link-bad 2>/dev/null || rc=$?
check 65 "$rc" 'HCL link requires the declared arity'
printf '%s\n' 'PASS: independent CHO1 objects, PC relocations, symbol/arity checks, unchanged main linked with replacement library.'
for n in coop-seal coop-open; do
    bin/chicken-feed <"view/$n.feed" | bin/chickenc >"obj/$n.from-view.cvm"
    cmp "obj/$n.from-view.cvm" "obj/$n.cvm"
done
printf 'PAYLOAD' >obj/seal-input
bin/chicken-coop-seal <obj/seal-input >obj/sealed
bin/chicken-coop-open <obj/sealed >obj/seal-result
cmp obj/seal-input obj/seal-result
cp obj/sealed obj/seal-bit
printf '\032' | dd of=obj/seal-bit bs=1 seek=32 conv=notrunc 2>/dev/null
bin/chicken-coop-open <obj/seal-bit >obj/seal-result
cmp obj/seal-input obj/seal-result
printf '\020' | dd of=obj/seal-bit bs=1 seek=32 conv=notrunc 2>/dev/null
rc=0; bin/chicken-coop-open <obj/seal-bit >obj/seal-result 2>/dev/null || rc=$?
check 65 "$rc" 'digest catches miscorrected triple flip'
if [ -s obj/seal-result ]; then fail 'damaged envelope published partially verified output'; fi
bin/chicken-coop-seal <obj/gcd.cvm >obj/gcd.coop
check 21 "$(bin/chicken-coop-run obj/gcd.coop)" 'protected program execution'
printf '%s\n' 'PASS: protected bytecode avoids partial release and its digest catches a triple-bit miscorrection.'
i=0
seed_value=73
: >obj/arithmetic.feed
: >obj/arithmetic.expected
while [ "$i" -lt 100 ]; do
    seed_value=$(( (seed_value*48271)%2147483647 ))
    a=$((seed_value%997))
    seed_value=$(( (seed_value*48271)%2147483647 ))
    b=$((seed_value%991))
    case $((i%3)) in
      0) op=ADD; e=$((a+b));;
      1) op=MUL; e=$((a*b));;
      2) op=SUB; tmp=$a; a=$((a+b)); e=$tmp;;
    esac
    printf 'LIT %s\nLIT %s\n%s\nPRINT\nLIT 10\nWRITE\n' "$a" "$b" "$op" >>obj/arithmetic.feed
    printf '%s\n' "$e" >>obj/arithmetic.expected
    i=$((i+1))
done
bin/chicken-feed <obj/arithmetic.feed | bin/chickenc >obj/arithmetic.cvm
bin/chicken-native 3<seed/egg <obj/arithmetic.cvm >obj/arithmetic.native
chmod +x obj/arithmetic.native
seed/egg obj/arithmetic.cvm >obj/arithmetic.vm.out
obj/arithmetic.native >obj/arithmetic.native.out
bin/chicken-interpreter 9<obj/arithmetic.cvm >obj/arithmetic.nested.out
for n in vm native nested; do cmp obj/arithmetic.expected "obj/arithmetic.$n.out"; done
printf '%s\n' 'PASS: deterministic 100-case arithmetic corpus vs reference in all three engines.'
# Never run an unchecked native code tail after accidental corruption.
cp obj/gcd.native obj/gcd.native-damaged
code_at="$(($(wc -c <seed/egg) + $(wc -c <obj/gcd.cvm)))"
printf '\000' | dd of=obj/gcd.native-damaged bs=1 seek="$code_at" conv=notrunc 2>/dev/null
rc=0; obj/gcd.native-damaged >obj/native-damaged.out 2>obj/native-damaged.err || rc=$?
check 65 "$rc" 'native checksum detects changed machine instruction'
if [ -s obj/native-damaged.out ]; then fail 'native corruption executed application'; fi
cp obj/gcd.native obj/gcd.native-damaged
printf '\377' | dd of=obj/gcd.native-damaged bs=1 seek="$(($(wc -c <seed/egg)+5))" conv=notrunc 2>/dev/null
rc=0; obj/gcd.native-damaged >obj/native-damaged.out 2>obj/native-damaged.err || rc=$?
check 65 "$rc" 'native checksum covers bytecode payload'
# Invalid instructions must be rejected even after an immediate HALT.
printf 'CHV1\045\000\000\000\000\000\000\000\000\000' >obj/bad-dead.cvm
for fixture in obj/bad.cvm obj/bad-dead.cvm; do
    rc=0; seed/egg "$fixture" >/dev/null 2>&1 || rc=$?
    check 65 "$rc" 'machine validates malformed and unreachable instructions'
    rc=0; bin/chicken-interpreter 9<"$fixture" >/dev/null 2>&1 || rc=$?
    check 65 "$rc" 'self interpreter validates malformed and unreachable instructions'
done
printf 'CHV1' >obj/headeronly.cvm
rc=0; bin/chicken-interpreter 9<obj/headeronly.cvm >/dev/null 2>&1 || rc=$?
check 65 "$rc" 'self interpreter requires one record'
for bogus in '\357\273\277' '\360\237\220' '\342\200\213' '\357\270\217' '\xff'; do
    printf "🐓🐓\n$bogus\n" >obj/utf8-invalid.ch
    reject_compile obj/utf8-invalid.ch
done
printf '%s\n' 'PASS: native code and bytecode corruption refused before execution; verifier preflights malformed unreachable code in both engines.'
# Test the project driver outside the installation directory, including filenames with spaces.
gui_tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp_files" "$gui_tmp"' EXIT HUP INT TERM
project="$gui_tmp/space coop"
cli="$prj/bin/chicken"
"$cli" new "$project" >/dev/null
check 'Hello, Chicken!' "$(cd "$gui_tmp" && "$cli" run 'space coop/main.chh4')" 'CLI new and run outside installation'
(cd "$project" && "$cli" check main.chh >/dev/null && "$cli" build main.chh ./hello)
check 'Hello, Chicken!' "$("$project/hello")" 'CLI builds native standalone'
"$cli" format "$project/main.chh" >"$gui_tmp/formatted.chh4"
cmp "$project/main.chh4" "$gui_tmp/formatted.chh4"
cp "$project/hello" "$gui_tmp/before"
rc=0; "$cli" build "$project/main.chh" "$project/hello" >"$gui_tmp/std" 2>"$gui_tmp/error" || rc=$?
check 73 "$rc" 'CLI no-clobber default'
cmp "$project/hello" "$gui_tmp/before"
printf '(fn main () (print undefined))\n' >"$project/invalid.chh"
rc=0; "$cli" build --force "$project/invalid.chh" "$project/hello" >"$gui_tmp/std" 2>"$gui_tmp/error" || rc=$?
check 65 "$rc" 'failed forced build preserves previous executable'
cmp "$project/hello" "$gui_tmp/before"
rc=0; "$cli" build --force "$project/main.chh" "$project/main.chh" >"$gui_tmp/std" 2>"$gui_tmp/error" || rc=$?
check 73 "$rc" 'source cannot be replaced even with force'
rc=0; "$cli" new "$project" >"$gui_tmp/std" 2>"$gui_tmp/error" || rc=$?
check 73 "$rc" 'new cannot overwrite an existing project'
printf "fixture\n" >"$project/input.txt"
(cd "$project" && "$cli" check "$prj/examples/files-high.chh4" >/dev/null)
[ ! -e "$project/report.txt" ] || fail 'check ran application side effects'
printf '(fn main () (exit 7))\n' >"$project/exit.chh"
rc=0; "$cli" run "$project/exit.chh" >/dev/null || rc=$?
check 7 "$rc" 'CLI propagates application exit code'
printf 'LIT 10\nLIT 0\nDIV\n' >"$project/fault.feed"
bin/chicken-feed <"$project/fault.feed" >"$project/fault.ch"
rc=0; "$cli" trace "$project/fault.ch" >"$gui_tmp/std" 2>"$gui_tmp/error" || rc=$?
check 70 "$rc" 'trace preserves failure status'
grep -Fq 'fault.ch:3:1 (PC 2)' "$gui_tmp/error"
"$cli" object examples/linked-main.chh4 "$project/main.cho"
"$cli" object examples/linked-math.chh4 "$project/math lib.cho"
"$cli" link "$project/app.cvm" "$project/main.cho" "$project/math lib.cho"
check 42 "$("$cli" run "$project/app.cvm")" 'CLI objects and linking'
mkdir "$gui_tmp/path"
for name in dirname mktemp rm cat chmod ln mv; do ln -s "$(command -v "$name")" "$gui_tmp/path/$name"; done
PATH="$gui_tmp/path" "$cli" build "$project/main.chh" "$project/no-host-compiler"
check 'Hello, Chicken!' "$(env -i "$project/no-host-compiler")" 'no Python or C toolchain on PATH'
printf '%s\n' 'PASS: developer CLI works off-tree with spaces; trace reports exact core source location; failed builds and aliases preserve files; no Python/C tools on PATH.'
science_tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp_files" "$gui_tmp" "$science_tmp"' EXIT HUP INT TERM
for app in pi-lab numerics-test; do
    cat stdlib/numerics.chh "examples/$app.chh" >"$science_tmp/$app.chh"
    ./bin/chicken format "$science_tmp/$app.chh" >"$science_tmp/$app.chh4"
    cmp "$science_tmp/$app.chh4" "examples/$app.chh4"
    ./bin/chicken run "examples/$app.chh4" >"$science_tmp/$app.vm"
    ./bin/chicken build "examples/$app.chh4" "$science_tmp/$app.native"
    "$science_tmp/$app.native" >"$science_tmp/$app.native.out"
    cmp "$science_tmp/$app.vm" "$science_tmp/$app.native.out"
done
cat >"$science_tmp/pi.expected" <<'PI'
sides: 8388608
inscribed P/D: [3.141592653589719784, 3.141592653589719813]
circumscribed P/D: [3.141592653589940097, 3.141592653589940126]
polygon pi bound: [3.141592653589719784, 3.141592653589940126]
Machin pi bound: [3.141592653589793144, 3.141592653589793372]
PI
cmp "$science_tmp/pi.expected" "$science_tmp/pi-lab.vm"
grep -Fx 'numeric checks passed' "$science_tmp/numerics-test.vm" >/dev/null
for expression in '(call muldiv 1 2 0)' '(call muldiv (- 0 1) 2 1)' ; do
    cat stdlib/numerics.chh >"$science_tmp/fail.chh"
    printf '\n(fn main () (print %s))\n' "$expression" >>"$science_tmp/fail.chh"
    status=0
    ./bin/chicken run "$science_tmp/fail.chh" >"$science_tmp/fail.out" || status=$?
    [ "$status" -eq 65 ] && [ ! -s "$science_tmp/fail.out" ] || exit 1
done
printf '%s\n' 'PASS: Chicken numerics at uint64 limits and 100 reference cases; polygon and Machin bounds identical in VM and native builds.'
for app in three-suns gravity-test; do
    ./bin/chicken run "examples/$app.chh4" >"$science_tmp/$app.vm"
    "./bin/$app" >"$science_tmp/$app.native"
    cmp "$science_tmp/$app.vm" "$science_tmp/$app.native"
    cmp "$science_tmp/$app.native" "tests/$app.expected"
done
for expression in '(call f_add (call f_limit) 1)' '(call f_sub (call f_neg (call f_limit)) 1)' '(call f_abs (+ (call f_limit) 1))' '(call f_div (call f_one) 0)' '(call f_sqrt (- 0 1))'; do
    cat stdlib/numerics.chh stdlib/fixed12.chh >"$science_tmp/fail.chh"
    printf '\n(fn main () (print %s))\n' "$expression" >>"$science_tmp/fail.chh"
    status=0
    ./bin/chicken run "$science_tmp/fail.chh" >"$science_tmp/fail.out" || status=$?
    [ "$status" -eq 65 ] && [ ! -s "$science_tmp/fail.out" ] || exit 1
done
printf '%s\n' 'PASS: signed fixed-point guardrails, two-body orbit and three-Sun first-contact convergence agree in VM and native builds.'

# 0.11: verify the prefix source, the combined compiler, and both diagnostics paths.
for n in high-debug high-checked; do
    bin/chicken-feed <"view/$n.feed" >"obj/$n.from-view.ch"
    cmp "obj/$n.from-view.ch" "src/$n.ch"
    cat "view/$n.feed" view/high.feed >"obj/$n.all.feed"
    bin/chicken-feed <"obj/$n.all.feed" >"obj/$n.all.ch"
    bin/chickenc <"obj/$n.all.ch" >"obj/$n.all.cvm"
    cmp "obj/$n.cvm" "obj/$n.all.cvm"
done
check '42 0' "$(bin/chicken run examples/assigned-high.chh)" 'fixed stale frame example'
bin/chicken format examples/assigned-high.chh >obj/assigned-high.chh4
cmp obj/assigned-high.chh4 examples/assigned-high.chh4
check '42 0' "$(bin/chicken run --checked examples/assigned-high.chh4)" 'checked fixed example'
sh tests/assignment.sh
sh tests/compiler-errors.sh
sh tests/runtime-errors.sh
sh tests/checked.sh
sh tests/source-map.sh
# 0.12: full numeric, static type and module regression suites.
sh tests/opcodes.sh
sh tests/literals.sh
sh tests/types.sh
bin/chicken-interpreter 9<obj/high.cvm <examples/types-high.chh >obj/typed-hcl.nested
bin/chicken-high <examples/types-high.chh >obj/typed-hcl.direct
cmp obj/typed-hcl.direct obj/typed-hcl.nested
sh tests/type-errors.sh
sh tests/typed-link.sh
check 'Chicken 0.31.0 (Linux x86-64)' "$(bin/chicken --version)" version
bin/chicken doctor >/dev/null
bin/chicken new --typed "$science_tmp/typed coop" >/dev/null
check 1 "$(bin/chicken run "$science_tmp/typed coop/main.chh4")" 'typed starter project'
for n in types-high typed-aviary; do
    bin/chicken format "examples/$n.chh" >"obj/$n.formatted"
    cmp "examples/$n.chh4" "obj/$n.formatted"
    bin/chicken run "examples/$n.chh" >"obj/$n.vm"
    bin/chicken build --force "examples/$n.chh4" "obj/$n.native"
    "obj/$n.native" >"obj/$n.native.out"
    cmp "obj/$n.vm" "obj/$n.native.out"
done
printf '%s\n' 'North  delta=-1  value=17.75  valid=true' >obj/types.expected
printf '%s\n' 100 1 true >obj/typed-aviary.expected
cmp obj/types.expected obj/types-high.vm
cmp obj/typed-aviary.expected obj/typed-aviary.vm
printf '%s\n' 'PASS: typed CLI template, example roundtrip, typed Chicken roots and KFC.'
# 0.13: reproducibility, shadow roots, managed heap, pressure, ABI.
sh rebuild-kfc.sh --check
sh tests/kfc-roots.sh
sh tests/kfc-link.sh
sh tests/kfc-stress.sh
printf '%s\n' 'PASS: Chicken core and KFC regression suite complete.'

sh tests/kun-locations.sh
sh tests/kun.sh
check '40320' "$(bin/kun run examples/factorial.kun)" 'Kun recursive factorial'
check '25.0
20.0' "$(bin/kun run examples/points.kun)" 'Kun records and arrays'
check '小鸡出生了！
100' "$(bin/kun run examples/first-chick.kun)" 'Kun UTF-8 and Aviary'
bin/kun doctor >/dev/null
printf '%s\n' 'PASS: Kun on Chicken 0.31.0, example suite and compiler check.'

# Installed imports, the five standard modules, and the end-to-end data example.
sh tests/std-numeric.sh
sh tests/std-string.sh
sh tests/std-collections.sh
sh tests/std-csv.sh
sh tests/std-integration.sh
printf '%s\n' 'PASS: Chicken and Kun built-in libraries.'

# 0.15: user modules, separate compilation and Egg. No network access needed.
sh tests/kun-modules-front.sh
sh tests/kun-project.sh
sh tests/egg-archive.sh
sh tests/egg-publish.sh
bash tests/egg-resolve.sh
bash tests/egg-workflow.sh
bash demo-egg.sh >obj/egg-demo.log 2>&1 || { cat obj/egg-demo.log >&2; exit 1; }
check 3 "$(grep -c '= 12.0$' obj/egg-demo.log)" 'native, bytecode and offline package demo'
printf '%s\n' 'PASS: Chicken / Kun / Egg 0.31.0 including reproducible two-package example.'

# Eggfile package declarations and local tasks.
bash tests/eggfile.sh
bash tests/eggfile-cases.sh
bash demo-eggfile.sh >obj/eggfile-demo.log
printf '%s\n' 'PASS: Eggfile two-project demo.'

# 0.16 type specialization, closed variants, recoverable library calls
sh tests/variant-hcl.sh
sh tests/kun-generics.sh
sh tests/kun-containers.sh
sh tests/kun-enums.sh
sh tests/std-string-result.sh
sh tests/std-csv-result.sh
sh tests/kun-recovery.sh
bin/egg doctor >/dev/null
# 0.17 editor tools, offline protocol and interactive debugger tests.
sh tests/format17.sh
python3 -I -B tests/index17.py
python3 -I -B tests/lsp17.py
sh tests/debug17.sh
python3 -I -B tests/process17.py
python3 -I -B tests/vsix17.py
# 0.18 system services, process lifecycle and loopback-only network checks.
sh build-system.sh --check
sh tests/os18.sh
sh tests/fs18.sh
sh tests/net18.sh
sh tests/task18.sh
sh tests/system18.sh
# Application libraries and an independent client checking a real SQLite file.
sh tests/json19.sh
sh tests/http19.sh
sh tests/regex19.sh
sh tests/datetime19.sh
sh tests/db19.sh
python3 -I -B tests/observations19.py
sh tests/abstractions20.sh
sh tests/closures20.sh
sh tests/async21.sh
sh tests/opt22.sh
sh tests/ffi23.sh
sh tests/flight23.sh
# 0.24: optimized register code, escaped locals, cache and JSON.
sh tests/inline24.sh
sh tests/sroa24.sh
python3 -I -B tests/register-diff24.py
sh tests/native24.sh
sh tests/cache24.sh
sh tests/json24.sh
# 0.25: compile parity, native dictionary updates and JSON.
python3 -I -B tests/compile25.py
sh tests/maps25.sh
sh tests/json25.sh
# 0.26: memory pipeline, cold launch and streaming data.
sh tests/launch26.sh
sh tests/json26.sh
sh tests/dataset26.sh
python3 -I -B tests/units26.py
# 0.27: typed numeric arrays, AVX2, parallel kernels and tables.
sh tests/num27.sh
sh tests/table27.sh
# CPU and managed-heap fast paths, including guarded fallbacks.
sh tests/scalar271.sh
sh tests/arrays271.sh
sh tests/gc271.sh
sh tests/count271.sh
# B-29 preview. Keep the unchanged -O suite above as the baseline.
sh tests/b29-cli.sh
sh tests/b29-ssa.sh
sh tests/b29-simd.sh
sh tests/b29-stream.sh
python3 -I -B tests/b29-div.py
bash tests/b29-egg.sh
python3 -I -B tests/equiv293.py
sh tests/b29-linked.sh
sh tests/b29-value.sh
sh tests/eq-bounds293.sh
sh tests/preview3.sh
python3 -I -B tests/egg294.py
sh tests/interop294.sh
sh tests/kfc294.sh
python3 -I -B tests/loops294.py
python3 -I -B tests/scalar295.py
python3 -I -B tests/window295.py
python3 -I -B tests/analysis295.py
python3 -I -B tests/egraph296.py
python3 -I -B tests/maps296.py
sh tests/json296.sh
python3 -I -B tests/escape297.py
python3 -I -B tests/kfc297.py
python3 -I -B tests/compact297.py
python3 -I -B tests/json-escape297.py
python3 -I -B tests/gcstress298.py
python3 -I -B tests/cards298.py
python3 -I -B tests/small298.py
python3 -I -B tests/arena299.py
python3 -I -B tests/strings299.py
python3 -I -B tests/kfc299.py
python3 -I -B tests/relocate299.py
python3 -I -B tests/policy2910.py
python3 -I -B tests/map2910.py
python3 -I -B tests/barrier2910.py
python3 -I -B tests/stats2911.py
python3 -I -B tests/json2911.py
python3 -I -B tests/alloc2911.py
python3 -I -B tests/policy2912.py
python3 -I -B tests/maps2912.py
python3 -I -B tests/json2912.py
python3 -I -B tests/decode2913.py
python3 -I -B tests/schedule2913.py
python3 -I -B tests/schedule-native2913.py
python3 -I -B tests/numeric2913.py
python3 -I -B tests/bytes2914.py
python3 -I -B tests/calls2914.py
python3 -I -B tests/scalars2914.py
python3 -I -B tests/heap2914.py
python3 -I -B tests/values2915.py
python3 -I -B tests/objects2915.py
python3 -I -B tests/dynamic2915.py
python3 -I -B tests/elastic2915.py
python3 -I -B tests/dispatch2916.py
python3 -I -B tests/objects2916.py
python3 -I -B tests/backend2916.py
python3 -I -B tests/address2916.py
python3 -I -B tests/tiers2917.py
python3 -I -B tests/objects2917.py
python3 -I -B tests/loops2917.py
python3 -I -B tests/runtime2917.py
python3 -I -B tests/tier-diff2917.py
python3 -I -B tests/jit2918.py
python3 -I -B tests/objects2918.py
python3 -I -B tests/loops2918.py
python3 -I -B tests/runtime2918.py
python3 -I -B tests/planner2918.py
python3 -I -B tests/ir300.py
python3 -I -B tests/egraph300.py
python3 -I -B tests/feedopt300.py
python3 -I -B tests/bootstrap300.py
python3 -I -B tests/ssa310.py
python3 -I -B tests/ipc310.py
python3 -I -B tests/codegen310.py
python3 -I -B tests/bootstrap310.py
printf '%s\n' 'PASS: Chicken / Kun / Egg 0.31.0 complete.'
