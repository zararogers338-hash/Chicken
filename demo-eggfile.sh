#!/usr/bin/env bash
# Two Eggfile projects, isolated local registry. No network or host installation.
set -euo pipefail
unset CDPATH
root=$(cd -P -- "$(dirname -- "$0")" && pwd)
egg=$root/bin/egg
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
trap 'exit 1' HUP INT TERM
export EGG_REGISTRY="$work/registry"
cp -R "$root/examples/eggfile/flock-stats" "$root/examples/eggfile/birdwatch" "$work/"
cd "$work/flock-stats"
"$egg" plan
"$egg" do ci --locked
"$egg" pack "$work/stats.egg"
cmp "$work/stats.egg" "$root/examples/eggs/flock-stats-1.0.0.egg"
"$egg" publish "$work/stats.egg"
cd "$work/birdwatch"
"$egg" plan
"$egg" install --locked
"$egg" do ci --locked
"$egg" do start --locked
.egg/build/birdwatch
