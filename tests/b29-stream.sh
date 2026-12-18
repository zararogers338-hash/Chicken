#!/bin/sh
# Check optimized output, slow-path entry, trap ordering and GC observables.
set -eu
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
trap 'exit 1' HUP INT TERM
export KUN_NATIVE_BACKEND=register KUN_CACHE_DIR="$work/cache"
unset KUN_B29_STREAM KUN_ARRAY_BACKEND KUN_GC_BACKEND KUN_REFERENCE
src=tests/b29-stream.kun
for check in "" "--checked"; do
    bin/kun build --b29 --opt-stats --force $check "$src" "$work/fast" 2>"$work/stats" ||
        { cat "$work/stats" >&2; exit 1; }
    grep -Eq 'stream_loops=[1-9]' "$work/stats" || { cat "$work/stats" >&2; exit 1; }
    KUN_B29_STREAM=off bin/kun build -O3 --opt-stats --force $check "$src" "$work/off" 2>"$work/disabled" ||
        { cat "$work/disabled" >&2; exit 1; }
    if grep -Eq 'stream_loops=[1-9]' "$work/disabled"; then exit 1; fi
    bin/kun build -O --force $check "$src" "$work/ordinary"
    bin/kun bytecode -O --force $check "$src" "$work/code.cvm"
    for key in A B C D E F G H I J K L; do
        printf '%s' "$key" > "$work/key"
        rc=0
        timeout 15 seed/egg-system "$work/code.cvm" <"$work/key" >"$work/expected" 2>"$work/diagnostic" || rc=$?
        if [ "$key" = A ]; then
            test "$rc" = 0
            test ! -s "$work/diagnostic"
            cp "$work/expected" "$work/results"
        else
            test "$rc" = 70
            test "$(cat "$work/expected")" = before
            case "$key" in
                B|I) error=E0303 ;;
                C|F|G|H|L) error=E0302 ;;
                D|E|J|K) error=E0313 ;;
            esac
            grep -Fq "$error" "$work/diagnostic"
        fi
        for variant in fast off ordinary; do
            status=0
            timeout 15 "$work/$variant" <"$work/key" >"$work/out" 2>"$work/err" || status=$?
            test "$status" = "$rc" || { echo "$variant/$key: got $status, expected $rc" >&2; exit 1; }
            cmp "$work/expected" "$work/out"
            cmp "$work/diagnostic" "$work/err"
        done
    done
    python3 -I -B - "$work/results" <<'PY'
import sys
from pathlib import Path

def quotient(a, b):
    q = abs(a) // abs(b)
    return -q if (a < 0) != (b < 0) else q

def split(a, b, start, base, divisor):
    rem = 0
    for i in range(start, len(a)):
        v = rem*base + a[i]
        b[i] = quotient(v, divisor)
        rem = v - b[i]*divisor
    return rem

def ordered(a, b, c):
    for i in range(len(a)):
        original = a[i]
        a[i] = original + i
        b[i] -= original
        c[i] = a[i] + b[i]

answers = []
for n, pos, d, q, sign in [
    (0,0,0,0,1), (1,1,0,0,-1), (3,7,0,0,1), (1,0,1,3,1),
    (13,1,41,17,-1), (65,0,-19,-31,1), (129,9,57121,25,-1),
    (137,8,2048,73,1), (1254,11,777,197,-1)
]:
    a = [(i*9983 + n*103) % 65521 for i in range(n)]
    b = [7-i for i in range(n)]
    c = [0]*n
    answers.append(split(a,c,pos,65521,d))
    answers.extend(c)
    r = s = 0
    for i in range(pos,n):
        left, right = r*65521 + a[i], s*65521 + a[i]
        u, v = quotient(left,d), quotient(right,q)
        r, s = left-u*d, right-v*q
        b[i] += sign*u
        a[i] = v
    answers.extend([max(pos,n),r,s]+a+b)
    ordered(a,b,c)
    answers.extend(c)
    ordered(a,a,b)
    answers.extend(a+b)
    ordered(c,c,c)
    answers.extend(c)
    old_a = a[:]
    b = [3*x-i for i,x in enumerate(a)]
    a = [v-original for v,original in zip(b,old_a)]
    answers.extend(a+b+[0]*n)
    answers.append(split(a,a,pos,65521,q))
    answers.extend(a)

a = [i*1009 + 19 for i in range(37)]
b = [0]*37
answers.append(split(a,b,0,100000000,97))
answers.extend(b)
a = [(1 << 63)-1-i for i in range(37)]
a[3], a[9], a[17], a[20] = -(1 << 63), 0, -1, (1 << 53)+1
for divisor in (17, -7, -(1 << 63)):
    b = [quotient(x,divisor) for x in a]
    answers.extend(b + [x - q*divisor for x,q in zip(a,b)])
    a = b

for divisor in (1, 2, 3, 256, (1<<31)-1, (1<<32)+1, (1<<53)+1, (1<<63)-1):
    a = [(1<<63)-1-i for i in range(19)]
    a[1], a[3], a[7], a[9], a[11], a[12] = -(1<<63), (1<<53)+1, -15, 0, divisor, divisor-1
    b = [quotient(v,divisor) for v in a]
    answers.extend(b+[v-divisor*q for v,q in zip(a,b)])

a = [i*13+20 for i in range(33)]
b = [0]*33
carry = 7
for i,x in enumerate(a):
    b[i] = carry + x//17
    carry = x%17
answers.extend([carry]+b)

def changed(a,b,d):
    for i,x in enumerate(a):
        q = quotient(x,d)
        left = x-1 - q*d
        right = x-1 - (q+2)*d
        b[i] = left-right
        a[i] = right
    for i,x in enumerate(a):
        a[i] = quotient(x,d)
        b[i] = i+7
        a[i] = x - a[i]*d

changed(a,b,11)
answers.extend(a+b)
changed(a,a,9)
answers.extend(a)
out = Path(sys.argv[1]).read_text().splitlines()
assert out[-1] == "OK" and out[-2].startswith("heap ") and len(out[-2].split()) == 8
assert list(map(int,out[:-2])) == answers
PY
done
echo 'PASS: B-29 multi-array loops, alias order, dynamic division, signed boundaries, empty ranges and KFC counters match VM, -O, fallback and integer oracle.'
echo 'PASS: B-29 array and division faults preserve first-error source, stdout, stderr and status with both arithmetic modes.'
