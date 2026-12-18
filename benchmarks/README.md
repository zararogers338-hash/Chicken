# Chicken 0.31.0 性能报告

**2026 年 12 月 18 日** · AMD Ryzen 9 9955HX3D · Linux x86-64 / WSL2 Ubuntu 24.04 · Node 24.19.0 / V8 13.6 · GCC 13.3

下列各组回答不同问题。横评按输入统计，PolyBench 按数值内核统计，构建实验只比较编译时间。三者不合并计分。下方列出完整结果、原始记录和测试方法，保留所有落后项。

## 八套程序横评

| 套件 | 题项 | 输入 | 快于 V8 | 快于 C |
|---|---:|---:|---:|---:|
| [Programming Language Benchmarks](0.31.0/eight/plb/README.md) | 18 | 37 | 25 | 4 |
| [Benchmarks Game](0.31.0/eight/game/README.md) | 10 | 10 | 6 | 1 |
| [Are We Fast Yet?](0.31.0/eight/awfy/README.md) | 14 | 14 | 7 | 1 |
| [Kostya Benchmarks](0.31.0/eight/kostya/README.md) | 6 | 6 | 2 | 0 |
| [PLB2](0.31.0/eight/plb2/README.md) | 4 | 4 | 3 | 0 |
| [Julia Microbenchmarks](0.31.0/eight/julia/README.md) | 8 | 8 | 8 | 0 |
| [PrimeView](0.31.0/eight/primes/README.md) | 1 | 1 | 0 | 0 |
| [Speed Comparison](0.31.0/eight/speed/README.md) | 1 | 1 | 0 | 0 |
| **合计** | **62** | **81** | **51** | **6** |

主表用开发版扩展后端，跨语言结果来自同机、同输入的本地实现。每个输入一票。若要求比对手至少少用 5% 的时间，领先 V8 的有 49 组，领先 C 的有 5 组。按每个套件内部题名合并，领先 V8 的有 38 / 62 项。40 组存在算法、表示、输出或执行边界适配，4 组只测一轮。这些数据不代表官方排行榜。

- [逐题成绩与限制](0.31.0/eight/README.md) · [CSV](0.31.0/eight/results.csv) · [JSON](0.31.0/eight/results.json) · [不同口径](0.31.0/eight/verdict.json)
- [离线交互报告](0.31.0/eight/report.html) · [核验记录](0.31.0/eight/verification.txt) · [编译产物对照](0.31.0/eight/image-proof.json)
- [AWFY 同核配对](0.31.0/eight/awfy-paired/README.md) · [31 组追踪](0.31.0/eight/regressions.json) · [19 组复查](0.31.0/eight/recheck.json) · [追加八对](0.31.0/eight/stability.json) · [另外 18 组配对](0.31.0/eight/paired.json)
- [优化开关](0.31.0/eight/features.json) · [运行时事件](0.31.0/eight/runtime.json) · [循环选层](0.31.0/eight/policy.json) · [原规模选层](0.31.0/eight/policy-full.json)

72 组编译输入在 0.30.0 和 0.31.0 的标准扩展后端上都生成了相同的可执行文件。主表胜次变化不能作为新版本加速的证据。文件中的 V30、V31 分别表示上述两个发行版本。

## 高性能计算 · PolyBench/C

| 组别 | 组合数 | 快于 V8 | 快于 GCC | V8 / Chicken | GCC / Chicken |
|---|---:|---:|---:|---:|---:|
| SMALL 主测 | 30 | 26 | 4 | 2.103 | 0.609 |
| MEDIUM 主测 | 4 | 4 | 0 | 3.793 | 0.493 |
| **12 轮主测合计** | **34** | **30** | **4** | **2.254** | **0.594** |
| **20 轮复查合计** | **34** | **29** | **4** | **2.211** | **0.595** |

比值是对手耗时除以 Chicken 耗时，先取各组合的中位数，再等权求几何平均。大于 1 表示 Chicken 较快。两轮都领先 V8 的有 29 组，C 在两轮中均有 30 组领先 Chicken。两版 Chicken 在这 34 组上编出的程序均逐字节相同。

[12 轮 CSV](polybench/results.csv) · [20 轮 CSV](polybench/repeat.csv) · [完整统计](polybench/summary.json) · [SMALL 原始计时](polybench/small.json) · [MEDIUM 原始计时](polybench/medium.json) · [SMALL 复查原始计时](polybench/repeat-small.json) · [MEDIUM 复查原始计时](polybench/repeat-medium.json)

[完整高性能计算结果](polybench/README.md) · [锁定的源码与输入](preview13/inputs.json) · [三种指令集上限的 102 项正确性检查](0.31.0/poly-paths.json)

目录 preview13 保留输入首次归档时的路径，以便验证 SHA-256。新计时使用 0.31.0 的开发版扩展后端。路径检查只核对输出和选用的代码路径，不用于速度统计。

## 编译器与无 Python 路径

| 对照 | 样本数 | 结果 |
|---|---:|---|
| [六种配置强制重建](0.31.0/build-times.json) | 216 次 | 四份相同的 0.30 源码，用 0.31 扩展后端重建的耗时中位数下降约 32.5% 至 46.9% |
| [按相同方式自举后比较](0.31.0/native-build-times.json) | 64 次 | 重建旧版生成器从 792.79 降到 228.44 毫秒，重建旧版等价图从 1073.63 降到 301.07 毫秒 |
| [无 Python 原生后端补测](0.31.0/native-samples.json) | 150 次 | 六项小规模程序比 0.30 自举路径快约 2.49 至 3.03 倍，仍落后于开发版扩展后端 |
| [分析进程通信](0.31.0/selfhost/ipc.log) | 每轮 180 次请求 | 不同请求从 546.47 降到 42.55 毫秒，重复请求从 530.85 降到 22.91 毫秒 |

[自举哈希](0.31.0/bootstrap.json) · [最小种子重建](0.31.0/selfhost/from-seed.log) · [原生生成器统计](0.31.0/selfhost/native.log) · [版本说明和验证边界](../docs/0.31.0.md)

## 复核和下载

在 [v0.31.0 Release](https://github.com/zararogers338-hash/Chicken/releases/tag/v0.31.0) 下载性能数据包，解压后用浏览器打开 benchmarks/0.31.0/eight/report.html。离线报告可搜索题名、按胜负筛选并展开每组的计时与内存明细。编译器包、编辑器和性能数据包的 SHA-256 均在同一页。

公开副本保留输出摘要和计时值。构建日志中本机临时工作区名称已统一替换，相关文件清单重新计算。上游数据及算法的许可见[第三方声明](../THIRD_PARTY.md)。
