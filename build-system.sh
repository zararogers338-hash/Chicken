#!/bin/sh
# Rebuild the optional system runtime without changing the original seed.
set -eu
caller=$PWD
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
trap 'exit 1' INT TERM HUP
mkdir "$work/seed"
cp seed/egg.s seed/blocks2914.inc seed/numeric.inc seed/system.inc seed/kfc_abi.inc seed/buffer25.inc "$work/seed/"
for component in os fs net task; do
    unit=seed/$(printf '%s18.inc' "$component")
    cp "$unit" "$work/seed/"
done
# The original bootstrap seed is still assembled without this bridge.
# Only regex and SQLite operations open their respective system libraries.
for provider in regex db; do
    cc -std=c11 -O2 -Wall -Wextra -Werror -fno-ident -fstack-protector-strong -fno-pie \
       -c "seed/${provider}19.c" -o "$work/$provider.o"
done
for provider in async21 ffi23 collection24 kfc_heap numeric2913 tier2917 json24 dataset26 num27 table27; do
    cc -std=c11 -O2 -Wall -Wextra -Werror -fno-ident -fstack-protector-strong -fno-pie \
       -DKUN_RUNTIME=1 -c "seed/$provider.c" -o "$work/$provider.o"
done
# Avoid host-specific flags in the baseline. Only target-attributed kernels
# may contain AVX2 instructions. Keep reductions free from reassociation.
cc -std=c11 -O3 -ffp-contract=off -fno-tree-vectorize -Wall -Wextra -Werror -fno-ident \
   -fstack-protector-strong -fno-pie -pthread -c seed/kernels27.c -o "$work/kernels27.o"
build_one() {
    file=$1
    shift
    (cd "$work"
     as --64 --defsym KUN_SYSTEM=1 "$@" seed/egg.s -o system.o
     cc -nostartfiles -no-pie -Wl,--build-id=none,-z,noexecstack,-z,relro,-z,now \
        -o "$file" system.o regex.o db.o async21.o ffi23.o collection24.o kfc_heap.o numeric2913.o tier2917.o json24.o dataset26.o num27.o table27.o kernels27.o -pthread -ldl -lc -lm)
}
case "${1:---check}" in
    --output)
        [ "$#" = 2 ] || exit 64
        case "$2" in /*) dest=$2 ;; *) dest=$caller/$2 ;; esac
        [ ! -e "$dest" ] && [ ! -L "$dest" ] || exit 73
        build_one egg-system
        stage=$(mktemp -- "$(dirname -- "$dest")/.kun-system.XXXXXXXX")
        trap 'rm -f -- "$stage"; rm -rf "$work"' EXIT
        cp -- "$work/egg-system" "$stage"
        chmod 755 "$stage"
        ln -T -- "$stage" "$dest" || exit 73
        ;;
    --check|--refresh)
        build_one egg-system
        build_one egg-app --defsym KUN_EMBEDDED=1
        build_one egg-tool --defsym KUN_EMBEDDED=1 --defsym KUN_TOOL=1
        for file in egg-system egg-app egg-tool; do
            if [ "${1:---check}" = --refresh ]; then
                cp "$work/$file" "seed/$file"
                chmod +x "seed/$file"
            else
                cmp "$work/$file" "seed/$file"
            fi
        done
        cc -std=c11 -O3 -Wall -Wextra -Werror -fno-ident -fstack-protector-strong -Wl,--build-id=none \
            tools/kun_feed25.c -o "$work/kun-feed25"
        if [ "${1:---check}" = --refresh ]; then
            cp "$work/kun-feed25" bin/kun-feed25
            chmod +x bin/kun-feed25
        else
            cmp "$work/kun-feed25" bin/kun-feed25
        fi
        cc -std=c11 -O3 -Wall -Wextra -Werror -fno-ident -fstack-protector-strong -Wl,--build-id=none \
            tools/kun_unit26.c -o "$work/kun-unit"
        cc -std=c11 -O2 -Wall -Wextra -Werror -fno-ident -fstack-protector-strong -Wl,--build-id=none \
            tools/launch26.c -o "$work/kun-launch" -ldl
        for file in kun-unit kun-launch; do
            if [ "${1:---check}" = --refresh ]; then
                cp "$work/$file" "bin/$file"
                chmod +x "bin/$file"
            else
                cmp "$work/$file" "bin/$file"
            fi
        done
        echo 'PASS: VM, standalone, compiler template, direct assembler, memory pipeline and launcher reproduced.'  
        ;;
    *) echo 'usage: sh build-system.sh [--check|--refresh|--output PATH]' >&2; exit 64 ;;
esac
