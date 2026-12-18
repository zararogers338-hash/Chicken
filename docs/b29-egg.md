# Egg 项目中的 B-29 原生构建

在 0.29.0-preview.13 发行包根目录打开 Linux x86-64 或 WSL2 终端。下面的命令新建一个独立应用，第一次编译时生成锁文件，第二次改用等价的短选项。

```sh
egg="$PWD/bin/egg"
"$egg" new --eggfile hello_b29
cd hello_b29
"$egg" build --b29 --verbose
"$egg" build -O3 --locked --verbose
./.egg/build/hello_b29
```

应用输出 `Hello, Kun!`。两种拼写都把 `--b29` 交给 Kun，生成同一位置的 CHN3 原生程序。编译器报告写到标准错误。可重复执行 `egg build --b29 --checked --opt-stats` 核对本次生成的代码，保留无符号算术检查。

## 构建与缓存

- B-29 对象单独存入 `.egg/cache/b29/`。首次选择 B-29 时通常能在 `--verbose` 报告中看到 compile。换成 `-O3` 再构建，只要工具链、选项和模块内容保持一致，就能看到 cached。
- 缓存内容是 CHO1 模块对象，最终原生程序仍由本次构建生成。`.egg/build/objects.tsv` 列出散列值、对象相对路径和相应源文件。开启 `--opt-stats` 时会重新编译模块以收集统计。
- 模块经过链接后，部分依赖单文件类型信息的优化可能无法启用。以编译器给出的优化位置计数为准。
- `--b29` 和 `-O3` 只适用于可执行应用的原生构建。普通 `egg build -O`、独立库对象和 `egg build --cvm` 保持原用法。与 `-O` 同时给出时优先使用 B-29。

## Eggfile 任务

```sh
"$egg" do ci --locked --b29
```

在上面的应用中，ci 依次执行 check、test 和 build。只有 build 步骤启用 B-29。run 和 test 仍沿用各自的执行流程。需要运行刚生成的原生程序时，请直接执行 `./.egg/build/hello_b29`。如果任务没有 build 步骤，Egg 会在开始执行任务前提示用法错误。

从发行包根目录运行 `bash tests/b29-egg.sh` 可检查别名、独立缓存、带空格的项目路径、跨模块调用、诊断模式和失败构建对已有产物的保护。[Egg 基础手册](egg.md) · [Eggfile 任务](eggfile.md)
