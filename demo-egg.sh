#!/usr/bin/env bash
# Work only in a temporary registry and temporary copies of the projects.
set -euo pipefail
unset CDPATH
root=$(cd -P -- "$(dirname -- "$0")" && pwd)
egg=$root/bin/egg
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
trap 'exit 1' INT TERM HUP
export EGG_REGISTRY=$tmp/registry
cp -R "$root/examples/eggs/flock-stats" "$root/examples/eggs/birdwatch" "$tmp/"
cd "$tmp/flock-stats"
"$egg" test --locked
"$egg" pack "$tmp/stats.egg"
cmp "$tmp/stats.egg" "$root/examples/eggs/flock-stats-1.0.0.egg"
"$egg" publish "$tmp/stats.egg"
cd "$tmp/birdwatch"
"$egg" install --locked
"$egg" tree --locked
"$egg" test --locked
"$egg" build --locked --verbose
.egg/build/birdwatch
"$egg" build --locked --cvm
"$root/bin/chicken" run .egg/build/birdwatch.cvm
# An already verified registry dependency can be re-used without a registry.
EGG_REGISTRY=$tmp/offline "$egg" run --locked
