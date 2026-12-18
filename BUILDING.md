# 从源码构建 Chicken 0.31.0

本仓库保留了源码、测试、引导材料和测量记录。开发版和独立原生版的预编译程序在 [v0.31.0 Release](https://github.com/zararogers338-hash/Chicken/releases/tag/v0.31.0)。验证环境是 Ubuntu 24.04 / WSL2，Linux x86-64。

## 最小重建

准备 GNU binutils、GCC、glibc 开发文件、常用 Unix 命令及系统开发库。在 Ubuntu 上可使用 build-essential、binutils、libffi-dev、libpcre2-dev、libsqlite3-dev。原生步骤的宿主工具白名单不含 Python。初始的项目可执行文件只有 seed/egg，另需 seed/compiler.cvm 和仓库内已生成的引导输入。

在源码仓库根目录运行。输出目录需要尚不存在。

~~~sh
./bin/kun bootstrap --full ./build
(cd build && sha256sum --quiet -c SHA256SUMS)
./build/toolchain/bin/kun doctor
./build/toolchain/bin/kun build --b29 examples/add.kun ./build/add
./build/add
./build/toolchain/bin/chicken run examples/classic.ch
~~~

后两条示例依次显示 42 和 3。build/toolchain 可以独立使用。比较相邻代的产物可执行以下命令。

~~~sh
cmp build/stage1/kun-chn3 build/stage2/kun-chn3
cmp build/stage2/kun-ssa build/public/kun-ssa
~~~

## 扩展开发环境

开发版还需要 Python 3.10 或以上版本。完整复现中有窗口目标，需要 SDL2 运行库与链接文件，可安装 libsdl2-dev。以下步骤在已完成上一步的干净克隆中执行，会在当前工作目录生成构建产物。请保留自己的本地修改。

~~~sh
set -eu
cp -p build/toolchain/bin/* bin/
cp -p build/toolchain/seed/egg-* seed/
sh build-kun.sh
mkdir -p build/extended
for w in kun-chn3 kun-feed-opt kun-ir kun-egraph kun-ssa; do
    KUN_B29_BACKEND=extended KUN_NATIVE_PASSES=required \
      bin/kun build --force --b29 "src/$w.kun" "build/extended/$w"
done
cp -p build/extended/kun-* bin/
as --64 --defsym GUI=1 seed/egg.s -o egg-window.o
ld --build-id=none -z noexecstack \
  --dynamic-linker /lib64/ld-linux-x86-64.so.2 egg-window.o \
  -L/lib/x86_64-linux-gnu -l:libSDL2-2.0.so.0 -o seed/egg-window
sh reproduce.sh
./bin/kun doctor
./bin/egg doctor
~~~

可以运行 `python3 -I -B tools/precompile310.py` 生成当前解释器可用的源哈希导入缓存。它们不在 Git 中。编辑器离线包通过 `python3 -I -B editors/build_vsix.py` 生成。扩展开发版还可执行 `./bin/kun bootstrap --extended ./build-extended`，在原生固定点之外再比较两代扩展工具。

## 验证和性能

~~~sh
python3 -I -B tests/bootstrap310.py
python3 -I -B tests/ssa310.py
python3 -I -B tests/codegen310.py
python3 -I -B tests/ipc310.py
sh tests/test.sh
~~~

各套件可能需要 Node.js、GNU time 和额外开发库。见[跑分和复测说明](benchmarks/README.md)。运行时间、硬件与编译器版本有关。若只需要核对已有记录，可直接运行各报告的离线检查，无需重跑计时。

## 发行说明

[原生固定点](benchmarks/0.31.0/bootstrap.json)和[版本技术说明](docs/0.31.0.md)记录了两条路径的区别。Git 源码树不带所有开发版二进制，因此开发版的 compiler.sha256 及下载包内的 SHA256SUMS 应在相应的解压目录核验。

仓库保留 0.31.0 的完整基准结果、复测源码和必要的历史测试输入。更早的重复实验目录与个人工作区未纳入发布。历史设计文档中的版本结论和命令仅用于记录当时的行为，当前行为以 0.31.0 的文档为准。
