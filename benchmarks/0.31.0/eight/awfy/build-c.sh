#!/bin/bash
set -eu
cd "$(dirname "$0")"
mkdir -p "$TMPDIR/awfy"
gcc -std=gnu11 -O3 -march=native -ffp-contract=off -fno-fast-math -Wall -Wextra c/driver.c -lm -o "$TMPDIR/awfy/cbench"
gcc --version >raw/gcc.txt
gcc -std=gnu11 -O3 -march=native -ffp-contract=off -fno-fast-math -Wall -Wextra c/extra.c -lm -o "$TMPDIR/awfy/cmore"
