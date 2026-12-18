#!/bin/bash
set -eu
cd "$(dirname "$0")"
: "${P:?Set P to the 0.31.0 installation}"
: "${TMPDIR:?Set TMPDIR to a scratch directory}"
mkdir -p "$TMPDIR/awfy" raw
dir=$TMPDIR/awfy
items=("$@")
if [ "$#" -eq 0 ]; then items=(kun/*.kun); fi
for f in "${items[@]}"; do
  n=$(basename "$f" .kun)
  cat "$f" > "$dir/$n.kun"
  if ! grep -q '^fn main(' "$f"; then cat main.inc >> "$dir/$n.kun"; fi
  if KUN_PASS_TRACE=1 KUN_NATIVE_PASSES=required KUN_NATIVE_BACKEND=register "$P/bin/kun" build --b29 --opt-stats --force "$dir/$n.kun" "$dir/$n" > "raw/$n.build.log" 2>&1; then
    printf "%s " "$n";printf '\001\000\002\000'| (cd "$dir"; timeout 5s "./$n") 
  else
    head -10 "raw/$n.build.log"
    exit 1
  fi
done
