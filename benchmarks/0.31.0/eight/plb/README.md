# Programming Language Benchmarks 实机对照

本目录独立实现了 9 道题的 17 组输入，另加 [Canada 第 18 组](canada/README.md)。其余 9 道和 Benchmarks Game 重合的题由 [game](../game) 复用。独立组见 [standalone.json](standalone.json)，跨目录汇总见 [results.json](results.json)。题目及规模依据 [作者发布的题目目录](https://programming-language-benchmarks.vercel.app/) 和 [PLB 的算法目录](https://github.com/hanabi1224/Programming-Language-Benchmarks/tree/main/bench/algorithm)。主要移植按题目页核对。Canada 样例另与 ad18b203dd17 归档逐字节核对。这里依照题意编写三方实现，结果适用于这些程序和数据，不能当成上游网站跑分。单项 full 表示完成该档原参数与计算，保留数值、简化排版。adapted 项列出了执行模型的调整。

|独立题|实测参数|说明|
|---|---|---|
|[helloworld](https://programming-language-benchmarks.vercel.app/problem/helloworld)|QwQ|核对完整问候语。短任务主要反映启动和输出成本。|
|[edigits](https://github.com/hanabi1224/Programming-Language-Benchmarks/blob/main/bench/algorithm/edigits/1.js)|100000、250001|三方用同一套 10⁸ 定点逆推法计算 e，保留八个额外数块。Python 在计时外用整型二分求和逐位校验。上游有更快的大整数算法，这里的 V8 数字只代表此移植。|
|[coro-prime-sieve](https://github.com/hanabi1224/Programming-Language-Benchmarks/blob/main/bench/algorithm/coro-prime-sieve/1.js)|1000、4000|适配。Kun 的运行时最多有 256 个任务，三方均把 128 个素数过滤器合为一级，一级接一个单槽信箱。Kun 使用 std.async 和鸡对象作信箱，JS 使用生成器，C 使用可恢复的状态机。全部输出素数。|
|[lru](https://github.com/hanabi1224/Programming-Language-Benchmarks/blob/main/bench/algorithm/lru/1.js)|100 × 500000、1000 × 1000000、1000 × 3000000|键空间为容量的十倍。双路 LCG，直接寻址配双向链表，输出命中与未命中数。|
|[merkletrees](https://github.com/hanabi1224/Programming-Language-Benchmarks/blob/main/bench/algorithm/merkletrees/1.js)|15、17|每棵完全树分配一个层序数组，兄弟哈希成对装入一个 64 位单元，叶子值隐含为 1。逐树递归建树、计算并写入哈希，额外检查伸展树和长寿树。反映数组树的成本，不代表每个节点都创建对象的 GC 测试。|
|[nsieve](https://github.com/hanabi1224/Programming-Language-Benchmarks/blob/main/bench/algorithm/nsieve/1.py)|10、12|每次筛三个规模，长度从 10000 × 2ⁿ 连续减半。三方均按 65536 分段。|
|[http-server](https://github.com/hanabi1224/Programming-Language-Benchmarks/blob/main/bench/algorithm/http-server/1.js)|500、3000|适配。逐个在回环接口发送 JSON POST，每次新建 TCP 连接，回送并累加数值。Kun、C 用子进程，Node 由事件循环调度。此项测串行请求耗时，不能推断大并发吞吐量。|
|[json-serde](https://github.com/hanabi1224/Programming-Language-Benchmarks/blob/main/bench/algorithm/json-serde/1.js)|sample 5000|适配。[原样例](https://github.com/hanabi1224/Programming-Language-Benchmarks/blob/main/bench/algorithm/json-serde/sample.json)解析后统一数字写法和缩进供三方读取。各输出一份对象及循环 5000 次解析和序列化所得的完整数组，逐个释放临时对象，进程外计算 SHA-256。上游同时持有全部文档并计算 MD5。[canada 15](canada/README.md) 另行分块测量并对照规范化输出。|
|[secp256k1](https://github.com/hanabi1224/Programming-Language-Benchmarks/blob/main/bench/algorithm/secp256k1/1.js)|500、2000|以公开测试向量做连续标量乘，逐轮恢复仿射坐标，核对最终两坐标的 16 位字序列。Kun 为自行编写的多精度运算，JS 用 BigInt，C 调用 OpenSSL，因此包含算法和库差异。这些可变时长示例仅用于公开基准。|

## 计时与校验

本节说明本目录单独测量的 17 组，重合项目与 Canada 的计时细节见相应目录。

本机为 WSL2 Linux x86-64，AMD Ryzen 9 9955HX3D。计时固定 CPU 14，同时其他核心也有测试，频率与共享缓存会波动。Kun 0.31.0 使用 build --b29，Node v24.19.0 使用默认 V8 13.6.233.17-node.51，GCC 13.3.0 使用 -O3 -march=native -ffp-contract=off。C 的 JSON 和 HTTP 用 json-c 0.17，椭圆曲线用 OpenSSL 3.0.13。Kun 没有把算法委托给自制 C 辅助库。

每组轮换顺序跑三轮。每次以 Python perf_counter_ns 测量从启动子进程到捕获全部 stdout 并退出的墙钟时间，取毫秒中位数。包括启动、JIT、运算和输出，不含构建与外部校验。没有减去问候语耗时。短题不可据此比较纯循环速度。保存了[每轮时间、字节长度、首尾、返回码、完整输出 SHA-256 和构建日志](raw)。同一组全部轮次、全部语言的完整输出必须相同。[额外校验](checks.txt)对 8 道题使用 Python 参考结果，椭圆曲线以 OpenSSL 的实现交叉核验。

[本次运行日志](raw/timing.log)按实际启动次序列出每轮用时和摘要前缀。先运行两档 edigits，随后运行其余 15 组。17 组共启动 153 次，均由同一台机器在 0.31.0 冻结后重跑。输入、三个实现和计时脚本与 0.30.0 对应档保持一致。

## 复测

在本目录下运行，按本机设置 KUN、NODE 及 CPU。Python 3.11 以上，需 GCC、OpenSSL 开发文件和 libjson-c.so.5。可先执行 check.py 校验已有数据。重测会更新本目录独立组结果，重合组按 [game](../game) 的脚本另跑。Canada 复测方法见子目录，所有数据就绪后在报告根目录运行 python3 assemble.py。

```sh
python3 check.py
export KUN_NATIVE_PASSES=required KUN_PASS_TRACE=1
export KUN=/path/to/bin/kun NODE=/path/to/node CPU=14
python3 run.py edigits
python3 run.py helloworld coro-prime-sieve lru merkletrees nsieve http-server json-serde secp256k1
python3 check.py
```

测量开始和结束时间见 [start.txt](raw/start.txt) 与 [end.txt](raw/end.txt)。[compiler.sha256](raw/compiler.sha256) 保存了构建入口、坤原生优化阶段、原生运行时、编译器模块和记录分配实现的指纹。[sources.sha256](raw/sources.sha256) 列出了本次复测使用的源码和配置。测量前后均检查这些文件，并核对发行包中的 benchmarks/0.31.0/compiler.sha256 完整清单。

[本次环境及文件指纹](raw/environment.txt)记录了运行时版本、参与测量的源码及编译后 ELF 的 SHA-256。它描述本次归档，复测不会自动改写。

本轮编译使用 KUN_NATIVE_PASSES=required 和 KUN_PASS_TRACE=1。构建日志中可核对 Graph.live 和 Flow.decode 两个阶段的原生选择记录。日志由驱动程序在计时前收集。等价图仅在符合条件的标量表达式中启用，不能把运行时间变化全部归因于等价图。
正式三方测试采用标准 --b29，单独的无 Python 后端验证不计入本表。

本次计时的九个 Kun 程序均与 0.30.0 归档的 SHA-256 完全相同。可对照两版 raw/environment.txt 内的 files 字段。运行耗时差不能归因于生成代码发生变化。
