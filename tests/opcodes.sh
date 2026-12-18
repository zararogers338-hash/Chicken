#!/bin/sh
# 0.12 signed integer / binary64 contract. Run from the project root.
set -eu
export LC_ALL=C
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' 0
trap 'exit 1' HUP INT TERM

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
status() {
    expected_rc=$1
    shift
    rc=0
    "$@" >"$tmp/actual" 2>"$tmp/stderr" || rc=$?
    [ "$rc" = "$expected_rc" ] || fail "$* expected exit $expected_rc, got $rc ($case_name)"
}

# Fix the numeric wire format, not just the agreement of two compilers.
case_name=encoding
printf CHV1 >"$tmp/expected.cvm"
n=62
for op in IADD ISUB IMUL IDIV IMOD ILT IPRINT FADD FSUB FMUL FDIV FLT FEQ FPRINT ITOF FTOI UTOF FTOU; do
    printf '%s\n' "$op" >>"$tmp/ops.feed"
    printf "\\$(printf '%03o' "$n")\000\000\000\000" >>"$tmp/expected.cvm"
    n=$((n+1))
done
printf '\045\000\000\000\000' >>"$tmp/expected.cvm"
bin/chicken-feed <"$tmp/ops.feed" >"$tmp/ops.ch"
bin/chickenc <"$tmp/ops.ch" >"$tmp/ops.cvm"
cmp "$tmp/expected.cvm" "$tmp/ops.cvm"
bin/chicken-object <"$tmp/ops.ch" >"$tmp/ops.cho"
bin/chicken-link <"$tmp/ops.cho" >"$tmp/linked.cvm"
cmp "$tmp/expected.cvm" "$tmp/linked.cvm"
bin/chicken-map <"$tmp/ops.ch" >"$tmp/map"
awk 'NR<=18 && ($1!=NR-1 || $2!=NR || $3!=1) {exit 1} END {if (NR!=19) exit 1}' "$tmp/map"

# Neither an opcode past the end nor a spurious argument may pass validation.
printf 'IADD 1\n' >"$tmp/extra.feed"
status 65 bin/chicken-feed <"$tmp/extra.feed"
for case_name in opcode80 arg62 arg79; do
    case "$case_name" in
        opcode80) group=🐤🏀🐔🐔🐓🐓; last=🐓; op=80; arg=0 ;;
        arg62)    group=🐤🏀🐓🏀🏀🐤; last=🐔; op=62; arg=1 ;;
        arg79)    group=🐤🏀🐔🐓🏀🏀; last=🐔; op=79; arg=1 ;;
    esac
    printf '%s🐓🐓🐓🐓🐓🐓🐓🐓🐓🐓🐓🐓🐓🐓🐓%s\n' "$group" "$last" >"$tmp/bad.ch"
    for tool in bin/chickenc bin/chicken-map bin/chicken-object; do
        status 65 "$tool" <"$tmp/bad.ch"
    done
    # Put the malformed record after HALT to exercise early verification.
    printf '\045\000\000\000\000' >"$tmp/records"
    printf "\\$(printf '%03o' "$op")\\00$arg\000\000\000" >>"$tmp/records"
    { printf CHV1; cat "$tmp/records"; } >"$tmp/bad.cvm"
    { printf 'CHO1\002\000\000\000\000\000\000\000'; cat "$tmp/records"; } >"$tmp/bad.cho"
    status 65 seed/egg "$tmp/bad.cvm"
    status 65 bin/chicken-interpreter 9<"$tmp/bad.cvm"
    status 65 bin/chicken-native 3<seed/egg <"$tmp/bad.cvm"
    status 65 bin/chicken-link <"$tmp/bad.cho"
done

# Use a single executable for the valid expressions. Each output is independent.
expr() {
    printf '%s|LIT 10|WRITE\n' "$1" | tr '|' '\n' >>"$tmp/program.feed"
    printf '%s\n' "$2" >>"$tmp/expected"
}
run_three() {
    bin/chicken-feed <"$tmp/program.feed" >"$tmp/program.ch"
    bin/chickenc <"$tmp/program.ch" >"$tmp/program.cvm"
    bin/chicken-native 3<seed/egg <"$tmp/program.cvm" >"$tmp/program"
    chmod +x "$tmp/program"
    status "$1" seed/egg "$tmp/program.cvm"
    cmp "$tmp/expected" "$tmp/actual"
    status "$1" bin/chicken-interpreter 9<"$tmp/program.cvm"
    cmp "$tmp/expected" "$tmp/actual"
    status "$1" "$tmp/program"
    cmp "$tmp/expected" "$tmp/actual"
}

case_name=results
hi='LIT 65536|MUL|LIT 65536|MUL'
imin="LIT 2147483648|$hi"
imax="$imin|LIT 1|SUB"
negone='LIT 0|LIT 1|ISUB'
negseven='LIT 0|LIT 7|ISUB'
expr "$imin|IPRINT" -9223372036854775808
expr "$imax|IPRINT" 9223372036854775807
expr "$negseven|LIT 2|IADD|IPRINT" -5
expr "$negseven|LIT 2|IMUL|IPRINT" -14
expr "$negseven|LIT 2|IDIV|IPRINT" -3
expr "$negseven|LIT 2|IMOD|IPRINT" -1
expr "$negone|LIT 0|ILT|PRINT" 1
expr 'LIT 0|LIT 1|SUB|PRINT' 18446744073709551615
expr "$negseven|ITOF|LIT 2|UTOF|FDIV|DUP|FPRINT|LIT 32|WRITE|FTOI|IPRINT" '-3.5 -3'
expr 'LIT 3|UTOF|LIT 2|UTOF|FDIV|DUP|FADD|FPRINT' 3.0
expr 'LIT 2|UTOF|LIT 3|UTOF|FSUB|LIT 4|UTOF|FMUL|FPRINT' -4.0
expr 'LIT 1|ITOF|LIT 2|ITOF|FLT|PRINT' 1
expr "$imin|LIT 0|FEQ|PRINT" 1
expr "$imin|FPRINT" -0.0
expr "$imin|ITOF|FTOI|IPRINT" -9223372036854775808
expr "$imin|LIT 1024|ADD|UTOF|FTOU|PRINT" 9223372036854775808
expr 'LIT 0|LIT 2048|SUB|UTOF|FTOU|PRINT' 18446744073709549568
expr 'LIT 1|UTOF|LIT 3|UTOF|FDIV|FPRINT' 0.333333333333333
expr 'LIT 1|UTOF|LIT 100000|UTOF|FDIV|FPRINT' 1.0e-5
run_three 0

# Every failure must stop all three engines without printing a result.
: >"$tmp/expected"
fault() {
    case_name=$1
    printf '%s\n' "$1" | tr '|' '\n' >"$tmp/program.feed"
    run_three 70
}
fault 'IADD'
fault 'LIT 1|FADD'
fault "$imax|LIT 1|IADD"
fault "$imin|LIT 1|ISUB"
fault "$imax|LIT 2|IMUL"
for op in IDIV IMOD; do
    fault "$imin|$negone|$op"
    fault "LIT 1|LIT 0|$op"
done
fault 'LIT 1|ITOF|LIT 0|FDIV'
fault "LIT 1|ITOF|$imin|FDIV"
fault "$imin|UTOF|FTOI"
fault 'LIT 0|LIT 1|SUB|UTOF|FTOU'
fault "$negone|ITOF|LIT 2|ITOF|FDIV|FTOU"
fault "LIT 2146435072|$hi|FPRINT"
fault "LIT 2146959360|$hi|LIT 0|FEQ"
fault "LIT 2146435071|$hi|LIT 4294967295|ADD|LIT 2|ITOF|FMUL"
printf '%s\n' 'PASS: all 18 signed and floating-point opcodes, wire checks, VM/native/interpreter results and traps.'
