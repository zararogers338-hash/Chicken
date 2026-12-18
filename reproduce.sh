#!/bin/sh
set -eu
cd "$(dirname "$0")"
mkdir -p obj bin
seed/egg seed/compiler.cvm < src/compiler.ch > obj/stage2.cvm
seed/egg obj/stage2.cvm < src/compiler.ch > obj/stage3.cvm
cmp seed/compiler.cvm obj/stage2.cvm
cmp obj/stage2.cvm obj/stage3.cvm
for n in pack feed interpreter; do
    seed/egg obj/stage3.cvm < "src/$n.ch" > "obj/$n.cvm"
done
seed/egg obj/pack.cvm 3<seed/egg <obj/stage3.cvm >bin/chickenc
for n in pack feed interpreter; do
    seed/egg obj/pack.cvm 3<seed/egg <"obj/$n.cvm" >"bin/chicken-$n"
done
chmod +x bin/chickenc bin/chicken-pack bin/chicken-feed bin/chicken-interpreter
# Nested bytecode can access the checked system channel too.
bin/chicken-pack 3<seed/egg-app <obj/interpreter.cvm >bin/chicken-interpreter
chmod +x bin/chicken-interpreter
bin/chickenc <src/compiler.ch >obj/stage4.cvm
cmp obj/stage3.cvm obj/stage4.cvm
bin/chicken-interpreter 9<obj/stage3.cvm <src/compiler.ch >obj/nested.cvm
cmp obj/stage3.cvm obj/nested.cvm
printf '%s\n' 'PASS: stage 1 = stage 2 = stage 3 = standalone stage 4 = nested compiler'
sha256sum seed/compiler.cvm obj/stage2.cvm obj/stage3.cvm obj/stage4.cvm obj/nested.cvm
bin/chickenc <examples/snake.ch >obj/snake.cvm
bin/chicken-pack 3<seed/egg <obj/snake.cvm >bin/creator-eater
chmod +x bin/creator-eater
bin/chickenc <src/native.ch >obj/native.cvm
bin/chicken-pack 3<seed/egg <obj/native.cvm >bin/chicken-native
chmod +x bin/chicken-native
bin/chicken-native 3<seed/egg <obj/stage3.cvm >obj/compiler.native
bin/chicken-native 3<seed/egg <obj/snake.cvm >bin/creator-eater-native
chmod +x obj/compiler.native bin/creator-eater-native
obj/compiler.native <src/compiler.ch >obj/aot-rebuild.cvm
cmp obj/stage3.cvm obj/aot-rebuild.cvm
printf '%s\n' 'PASS: native x86-64 compiler also reproduces the fixed point'
for n in coop-encode coop-decode coop-test; do
    bin/chickenc <"src/$n.ch" >"obj/$n.cvm"
    bin/chicken-pack 3<seed/egg <"obj/$n.cvm" >"bin/chicken-$n"
    chmod +x "bin/chicken-$n"
done
bin/chickenc <examples/aviary-tests.ch >obj/aviary-tests.cvm
bin/chicken-native 3<seed/egg <obj/aviary-tests.cvm >bin/chicken-aviary-test
bin/chickenc <examples/window-snake.ch >obj/window-snake.cvm
bin/chicken-native 3<seed/egg-window <obj/window-snake.cvm >bin/creator-eater-window
chmod +x bin/chicken-aviary-test bin/creator-eater-window
for n in high high-encode; do
    bin/chickenc <"src/$n.ch" >"obj/$n.cvm"
    bin/chicken-pack 3<seed/egg <"obj/$n.cvm" >"bin/chicken-$n"
    chmod +x "bin/chicken-$n"
done
bin/chickenc <src/map.ch >obj/map.cvm
bin/chicken-pack 3<seed/egg <obj/map.cvm >bin/chicken-map
chmod +x bin/chicken-map
bin/chickenc <examples/raw-video.ch >obj/raw-video.cvm
bin/chicken-native 3<seed/egg-window <obj/raw-video.cvm >bin/chicken-raw-video
bin/chicken-build core examples/raw-video-fixture.ch bin/chicken-raw-fixture
chmod +x bin/chicken-raw-video
# The two-instruction mode prefixes have no labels, operands are immediate.
for variant in high-debug high-checked; do
    cat "src/$variant.ch" src/high.ch >"obj/$variant.ch"
    bin/chickenc <"obj/$variant.ch" >"obj/$variant.cvm"
    bin/chicken-pack 3<seed/egg <"obj/$variant.cvm" >"bin/chicken-$variant"
    chmod +x "bin/chicken-$variant"
done
for n in object link; do
    bin/chickenc <"src/$n.ch" >"obj/$n.cvm"
    bin/chicken-pack 3<seed/egg <"obj/$n.cvm" >"bin/chicken-$n"
    chmod +x "bin/chicken-$n"
done
for n in coop-seal coop-open; do
    bin/chickenc <"src/$n.ch" >"obj/$n.cvm"
    bin/chicken-pack 3<seed/egg <"obj/$n.cvm" >"bin/chicken-$n"
    chmod +x "bin/chicken-$n"
done
bin/chicken build --force examples/pi-lab.chh4 bin/pi-lab
for app in three-suns gravity-test; do
    cat stdlib/numerics.chh stdlib/fixed12.chh stdlib/gravity2d.chh "examples/$app.chh" >"obj/$app.merged.chh"
    bin/chicken format "obj/$app.merged.chh" >"obj/$app.chh4"
    cmp "obj/$app.chh4" "examples/$app.chh4"
    bin/chicken build --force "examples/$app.chh4" "bin/$app"
done

# Build Kun from its canonical four-symbol source using the new Chicken tools.
sh build-kun.sh
sh build-eggfile.sh
sh build-stdlib.sh --check
# Build the standard-library and ML demo from its canonical glyph form.
bin/kun format examples/learn.kun >obj/learn.chh4
cmp obj/learn.chh4 examples/learn.chh4
bin/chicken build -O --force examples/learn.chh4 bin/learn
# 0.16 generic records and recoverable input, both readable and four-glyph forms.
for n in generics recover net-loopback tasks bird-service observations; do
    bin/kun format "examples/$n.kun" >"obj/$n.chh4"
    cmp "obj/$n.chh4" "examples/$n.chh4"
    bin/kun build -O --force "examples/$n.kun" "bin/$n"
done
# Reproduce the prebuilt two-module, optimized example with the supplied host.
bin/kun build -O --force examples/flight/main.kun examples/flight/flight

# 0.31. Rebuild every installed optimizer with the previous generation
# mandatory; a reference fallback must not be mistaken for a fixed point.
checkdir=$(mktemp -d)
trap 'rm -rf "$checkdir"' EXIT
python3 -I -B tools/kfc_elastic.py >"$checkdir/kun-elastic.feed"
cmp view/kun-elastic.feed "$checkdir/kun-elastic.feed"
for n in kun-chn3 kun-feed-opt kun-ir kun-egraph kun-ssa; do
    KUN_NATIVE_PASSES=required KUN_BOOTSTRAP_ROOT="$PWD/bin" KUN_PASS_TRACE=1 \
        bin/kun build --force --b29 --opt-stats "src/$n.kun" "$checkdir/$n" 2>"$checkdir/$n.log" ||
        { cat "$checkdir/$n.log" >&2; exit 1; }
    grep -q 'Kun pass kun-ir .*native' "$checkdir/$n.log"
    cmp "bin/$n" "$checkdir/$n"
done
grep -q 'Kun pass ssa engine=kun' "$checkdir/kun-egraph.log"
grep -q 'Kun pass egraph engine=kun status=REDUCED' "$checkdir/kun-egraph.log"
printf '%s\n' 'PASS: all five B-29 Kun tools reproduce with native IR and equality saturation.'
