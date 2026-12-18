#!/bin/sh
set -eu
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
trap 'exit 1' INT TERM HUP
cat src/kun-head.chh src/kun-lexer.chh src/eggfile.chh >"$tmp/parser.chh"
bin/chicken format "$tmp/parser.chh" >"$tmp/parser.chh4"
case ${1:-verify} in
    --refresh) cp "$tmp/parser.chh4" src/eggfile.chh4 ;;
    verify) cmp "$tmp/parser.chh4" src/eggfile.chh4 ;;
    *) echo 'usage: sh build-eggfile.sh [--refresh]' >&2; exit 64 ;;
esac
bin/chicken build --force src/eggfile.chh4 bin/egg-parse
