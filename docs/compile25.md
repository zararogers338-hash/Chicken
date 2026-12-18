# 0.25 · 第一次编译做了哪些减法

打开新文件后运行 `kun bytecode` 的耗时，与第二次执行 `kun run` 命中缓存后的耗时是两个不同指标。本版直接减少了从源码生成字节码时的工作。没有新增后台编译服务，也不需要提前运行用户程序。

## 看看同一份源码的两条路径

在 Linux x86-64 或 WSL2 Ubuntu 的发行包根目录执行以下命令。

```sh
work=$(mktemp -d)
KUN_NO_CACHE=1 ./bin/kun bytecode benchmarks/records.kun "$work/direct.cvm"
KUN_REFERENCE=1 ./bin/kun bytecode benchmarks/records.kun "$work/canonical.cvm"
cmp "$work/direct.cvm" "$work/canonical.cvm"
./bin/kun run "$work/direct.cvm"
```

两个文件应相同。程序输出 5000。第一条命令走默认的快速路径。第二条命令强制经过四图符中间文件，便于检查一致性。KUN_REFERENCE 不会把编译器本身降级到 0.24。跨版本实测使用了完整的旧版发行包。

## 源码到字节码

| 环节 | 0.25 的处理 |
|---|---|
| 语法选择 | 对普通文件保守识别是否需要扩展语法。没有扩展时可直接执行自举解析器。流输入、复杂语法和无法确认的情况保留 Python 展开路径 |
| 前端程序 | Kun 解析器与两种带源码定位的 HCL 编译器由原先的编译器源码构建，用 CHN3 本机代码执行 |
| 编译器输出 | 仅编译器模板使用 32 KiB 的缓冲区。批量写入前、退出前刷新。普通应用程序的流行为保持原样 |
| 指令组装 | 对高层前端生成的独立单元直接解析 Feed。保留标签重定位、操作数和容量检查，并追加隐式 HALT，输出原有 CHV1 |
| 原生构建 | 适用的单文件 `kun build -O` 在一个 Python 进程里完成 IR 优化和后端生成。大块原生代码的完整性摘要由编译工具计算，格式仍为 CHN3 |

在旧流程中，高层编译器先产生文本指令。chicken-feed 把它们展开为四图符，chickenc 随即再次解析。打印 42 的短程序也会带上运行时辅助例程，展开后的核心源码约为 315 KB。新路径省去了这次往返。用户仍然可以直接编写 .ch 和 .feed，也能用 `kun format` 导出高级四图符 .chh4。对象文件、需要链接的单元和用户直接提交的底层文本沿用原有工具。直接组装器不接受的输入会交还原工具诊断。

普通无优化编译和优化原生构建的结果请分开看。前者不经过 x86-64 原生指令选择。后者还包括优化、GNU 汇编和生成 ELF。启动脚本时，`kun run` 使用的仍是字节码虚拟机。单文件的编译缓存规则见[缓存说明](cache.md)。

## 可复查的实现

- [直接组装器与语法选择](../tools/kun_feed25.c)只处理规定的操作和操作数。指令编号与原有核心一致。
- [编译器输出缓冲](../seed/buffer25.inc)仅在编译专用的 seed/egg-tool 模板时启用。seed/egg 及 seed/compiler.cvm 仍作为自举起点。
- [构建脚本](../build-system.sh)可从随包源码复建模板和直接组装器。执行 `sh build-system.sh --check` 核对本机重建的字节。修改源码后可在工程副本中运行 `sh build-system.sh --refresh`、`./reproduce.sh`。参考环境为 Ubuntu 24.04、GCC 13、GNU binutils 2.42、Python 3.12，并安装 SQLite、PCRE2 和 libffi 开发头文件。工具版本不同可能产生不同的二进制文件。
- [对照测试](../tests/compile25.py)覆盖标签跳转、错误、源码坐标、扩展语法以及普通和优化产物。运行 `python3 -I -B tests/compile25.py` 可以复核。
- 性能报告（历史归档）单独列出无缓存字节码编译、优化原生构建和脚本首次运行。
