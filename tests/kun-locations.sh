#!/bin/sh
# Check the dedicated Kun HCL frontends against hand-authored lowering output.
set -eu
cd "$(dirname "$0")/.."
export LC_ALL=C
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' 0
trap 'exit 1' HUP INT TERM
fail() {
    printf 'FAIL: %s: %s\n' "$frontend" "$*" >&2
    cat "$tmp/err" >&2
    exit 1
}

diagnostic() {
    rc=0
    "$frontend" >/dev/null 2>"$tmp/err" || rc=$?
    [ "$rc" = 65 ] && grep -Fxq "$1" "$tmp/err" || fail "$1"
}
compile() {
    "$frontend" >"$tmp/high.feed" 2>"$tmp/err" || fail 'lowering failed'
    cat "$tmp/high.feed" view/aviary.feed >"$tmp/whole.feed"
    bin/chicken-feed <"$tmp/whole.feed" >"$tmp/source.ch"
    bin/chickenc <"$tmp/source.ch" >"$tmp/program.cvm"
}
fault() {
    rc=0
    seed/egg "$tmp/program.cvm" >"$tmp/out" 2>"$tmp/err" || rc=$?
    [ "$rc" = 70 ] && [ ! -s "$tmp/out" ] && grep -Fxq "$1" "$tmp/err" || fail "$1"
}

for frontend in bin/kun-high bin/kun-high-checked; do
    # Exercise the streaming path, typed signature pass and typed body replay.
    printf '(fn main ()\n#62:43\r\n(print missing))\n' |
        diagnostic "Chicken E0101 at 62:50: undefined variable 'missing'"
    diagnostic "Chicken E0504 at 145:32: unknown type 'nosuch'" <<'HCL'
(typed)
(fn f ((
#145:32
nosuch x)) (return))
(fn main ())
HCL
    diagnostic 'Chicken E0503 at 21:765: expected int, got bool' <<'HCL'
(typed)
(fn main () (let (int n)
#21:765
true))
HCL

    # An operator's location survives the later markers on its arguments.
    compile <<'HCL'
(typed)
(fn main ()
#1:1
(let a (array int 2))
(
#72:3
store a
#35:17
2 8))
HCL
    for site in '1 1' '35 17' '35 19' '72 3'; do
        grep -Fxq "#@ $site main" "$tmp/high.feed" || fail "missing map $site"
    done
    fault "Chicken E0302 at 72:3 in main: 'a' index 2 out of bounds (length 2)"

    # One token per line, with a fresh location even before delimiters.
    # A literal hash must stay in the string and never turn into a directive.
    compile <<'HCL'
(typed)
#1:1
(
#1:1
fn
#1:4
main
#1:8
(
#1:9
)
#2:4
(print "#12:9")
#4:6
(print 42)
#5:1
)
HCL
    [ "$(seed/egg "$tmp/program.cvm")" = '#12:942' ] || fail 'marker consumed a token'

    # Both variants expose source maps, but only the checked one traps wrap.
    compile <<'HCL'
(typed)
(fn main () (print (
#46:15
-
#46:12
1u
#46:17
2u)))
HCL
    case "$frontend" in
        bin/kun-high)
            [ "$(seed/egg "$tmp/program.cvm")" = 18446744073709551615 ] || fail 'default uint wrap' ;;
        bin/kun-high-checked)
            fault 'Chicken E0308 at 46:15 in main: unsigned subtraction underflow' ;;
    esac
done
printf '%s\n' 'PASS: Kun byte positions on streaming and typed passes, source maps, runtime bounds and checked arithmetic.'
