# regex-redux

按 [PLB 的 regex-redux 题意](https://github.com/hanabi1224/Programming-Language-Benchmarks/blob/main/bench/algorithm/regex-redux/1.py) 跑三档完整输入。用 [同一份 FASTA 程序](../fasta.c) 在计时外生成，两次生成的整文件 SHA-256 相同。前两档给 Programming Language Benchmarks，第三档给 Benchmarks Game。下表的 N 是 FASTA 生成参数。

|N|文件字节|去掉头部和换行|五次替换后长度|
|---:|---:|---:|---:|
|250000|2,541,745|2,500,000|1,369,394|
|2500000|25,416,745|25,000,000|13,694,114|
|5000000|50,833,411|50,000,000|27,388,361|

每个程序读取整份输入，做清洗、九次大小写敏感的非重叠匹配计数、五次顺序替换，打印九个表达式及计数、原长、清洗长度和最终长度。三方输出按字节核对，另由 Python 的 re 在计时外整份读取和复算。[原始记录](raw)含每次完整输出、输入 SHA-256、返回码、计时和 Python 参考结果。

## 实现及差异

- [Kun](regex.kun) 直接用 std.regex 的 count 和 replace_all。其运行时使用 PCRE2，单次请求有 64 KiB 长度限制。0.31.0 在每个进程内最多缓存 16 个已编译模式，允许字母、正字符组和有限分支等简单模式请求 JIT。九个计数模式符合这一条件，含重复的清洗和末尾替换仍按普通路径执行。程序每次读 20000 字节，保留未读完的一行，先按完整行清洗，再分段完成全部正则操作。由 Kun 完成分块和跨块状态处理，运行时使用通用正则接口。0.31.0 的[构建日志](raw/kun.build.txt)列出可走正则快速路径和字符串处理路径的调用位置数。它们是编译统计，每次执行仍可能回退。
- 九个计数模式不会跨越大写 A 后或小写 cg 与 a 之间的切点。前三次替换的模式不含 A 或 g。第四次只匹配前面生成的完整尖括号标记。[check.py](check.py) 展开短模式的所有字符组合并穷举检查切点。切分仅针对指定 FASTA 数据。对缺乏可切位置的异常长序列，程序报错退出。
- 最后一次替换允许竖线之间有任意多个非竖线字符。每块完成替换后，若末尾的最后一个特殊字符是竖线，则将该竖线及其后的文本留给下一块。若最后出现的是替换生成的短横线，表示匹配已经完成。原始碱基序列不含短横线和竖线。
- [Node](regex.cjs) 通过内置 RegExp 处理整份输入。[C](regex.c) 用 PCRE2 10.42 并请求 JIT，处理整份输入。Kun 需要分块、复制并反复提交正则请求，这些开销计入成绩。分数反映各自的正则与内存处理路径，无法单凭它判断编译器循环优化的效果。

## 计时与复现

WSL2 Linux x86-64，固定 CPU 0。每组三轮，每轮轮换启动顺序。Python 使用 perf_counter_ns 从启动新进程计到回收并收到所有输出，含文件读取、JIT、计算及输出，排除编译、输入生成和外部校验。报告墙钟毫秒中位数。Kun 0.31.0 使用 --b29，Node v24.19.0 使用默认 V8 13.6.233.17-node.51，GCC 13.3.0 使用 -O3 -march=native -ffp-contract=off。和其他题的脚本相比，此独立驱动直接捕获输出，不记录峰值内存。

[重建输入记录](raw/prepare.log)、[按顺序记录的计时](raw/timing.log)和[单独生成的参考输出长度](raw/oracle.log)均来自本次重测。三档共启动 27 次。源程序、输入及轮次与 0.30.0 相同，两次均使用逻辑 CPU 0。其他核心并发负载、缓存和调度仍会影响跨版本比较。

在本目录运行。只核验随包结果需要 Python，重测还需要运行时、GCC 和 PCRE2 开发库。

```sh
python3 check.py
export KUN_NATIVE_PASSES=required KUN_PASS_TRACE=1
export DNA="$(mktemp -d)"
python3 prepare.py
KUN=/path/to/bin/kun NODE=/path/to/node CPU=0 python3 run.py
python3 check.py --oracle
python3 check.py
```

测量开始和结束时间见 [start.txt](raw/start.txt) 与 [end.txt](raw/end.txt)。[compiler.sha256](raw/compiler.sha256) 保存了构建入口、坤原生优化阶段、原生运行时、编译器模块和记录分配实现的指纹。[sources.sha256](raw/sources.sha256) 列出了本次复测使用的源码和配置。测量前后均检查这些文件，并核对发行包中的 benchmarks/0.31.0/compiler.sha256 完整清单。

[本次环境及文件指纹](raw/environment.txt)记录了运行时版本、参与测量的源码及编译后 ELF 的 SHA-256。它描述本次归档，复测不会自动改写。

本轮编译使用 KUN_NATIVE_PASSES=required 和 KUN_PASS_TRACE=1。构建日志中可核对 Graph.live 和 Flow.decode 两个阶段的原生选择记录。日志由驱动程序在计时前收集。等价图仅在符合条件的标量表达式中启用，不能把运行时间变化全部归因于等价图。
正式三方测试采用标准 --b29，单独的无 Python 后端验证不计入本表。

## 两代生成物的核对

本次计时的 Kun 和 C 可执行文件与 0.30.0 归档中的同题文件 SHA-256 各自相同。可在本版和上一版的 raw/environment.txt 对照 files 下的 kun_elf 和 c_elf。该样例在标准 B-29 路径上保留了相同机器码，跨轮时间差不能用于推断编译器生成代码变慢或提速。
