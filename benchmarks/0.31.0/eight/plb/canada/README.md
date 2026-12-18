# PLB json-serde · canada 15

[上游题目](https://programming-language-benchmarks.vercel.app/problem/json-serde)的 canada 15 档已按真实数据和完整次数实测。每个进程解析并输出一个对象，再逐份解析和序列化 15 个对象组成数组。每种语言独立启动三轮。

| 指标中位数 | Kun | Node/V8 | C 和 json-c |
|---|---:|---:|---:|
| 毫秒 | 1,729.66 | 406.58 | 694.91 |
| 峰值 RSS，KiB | 6,576 | 94,956 | 27,012 |
| 完整输出字节数 | 36,016,450 | 33,443,762 | 36,016,450 |

## 输入与参照

[随附输入](canada.json)取自 [PLB 提交 ad18b203dd17 的原始文件](https://github.com/hanabi1224/Programming-Language-Benchmarks/blob/ad18b203dd17/bench/algorithm/json-serde/canada.json)。文件长 2,251,051 字节，GeoJSON 内含 480 个环、55,563 对坐标。SHA-256 为 `f83b3b354030d5dd58740c68ac4fecef64cb730a0d12a90362a7f23077f50d78`。

实际来源归档是 Go 模块代理提供的 [v0.0.0-20250731004556-ad18b203dd17](https://mirrors.aliyun.com/goproxy/github.com/hanabi1224/!programming-!language-!benchmarks/@v/v0.0.0-20250731004556-ad18b203dd17.zip)。归档 SHA-256 为 `5b0e2f60860163dcc50e53a92186cdba5b2733757943548943e503cba8b2eb9d`，库的许可见 [LICENSE.data](LICENSE.data)。独立取自 [Ubuntu simdjson 0.2.1 源码归档](https://mirrors.aliyun.com/ubuntu/pool/universe/s/simdjson/simdjson_0.2.1.orig.tar.gz) 的 jsonexamples/canada.json 也具有相同的 SHA-256。

## 适配与校验

[上游 JS 程序](https://github.com/hanabi1224/Programming-Language-Benchmarks/blob/ad18b203dd17/bench/algorithm/json-serde/1.js)读一次输入，保留 15 份解析树并输出两个 MD5。这里按本项目的 sample 档方式做流式输出，标为 adapted。三方每次都重读文件，共读 16 次，结果写入常规文件，摘要和交叉验证移到计时外。

- [Kun](canada.kun) 以 16 KiB 读取，按完整坐标对切分成小批次，每批经 std.json.parse 与 std.json.stringify 后输出。根对象将坐标替换成空数组，另做语法和键名验证。分帧逻辑只适用于这份 Polygon 文档及其层级结构。分块控制了峰值内存，同时带来了额外扫描和拼接。
- [JS](canada.js) 与 [C](canada.c) 每次都整体解析，再序列化并释放。V8 使用 JSON.parse / JSON.stringify，C 使用 json-c 0.17。Kun 和 C 保留输入的十进制数字写法，V8 用更短的等值写法。完整结果的字节长度和未规范化摘要存在差异。
- [核验脚本](run.py)以 Python 独立解析完整对象并对照原始输入，然后逐字节检查第二行确实为第一行的 15 份副本按 JSON 数组语法拼接。它再通过 V8 统一数字写法，全对象规范化字节须相等。由此核验单对象与完整数组 MD5 分别为 `07fd9a46e2a508c189b6657d6576431c`、`52787d05e9398dc8a207d2eef7d3c0d5`。单份和三份摘要还与[上游三份样例答案](https://github.com/hanabi1224/Programming-Language-Benchmarks/blob/ad18b203dd17/bench/algorithm/json-serde/canada_3_out)逐项核对。十五份参考值由上游 JS 序列化规则计算。

## 复现

WSL2 Ubuntu 24.04.5，AMD Ryzen 9 9955HX3D，CPU 8。Kun 0.31.0 使用 build --b29，Node v24.19.0 搭载 V8 13.6.233.17-node.51，GCC 13.3.0 使用 `-O3 -march=native -ffp-contract=off`。计时包括进程启动、读取、解析、序列化及完整输出。三轮轮换顺序，峰值 RSS 用 GNU time 的 %M 记录。[原始数据](raw.json)包含九次启动的时间、内存、长度、原始及规范化摘要和编译日志。[汇总](results.json)列出中位数。

安装 GNU time 和 libjson-c.so.5，设置 KUN、NODE 为可执行文件路径或从 PATH 查找，进入本目录运行。复测会更新本目录结果文件。

~~~sh
CPU=8 python3 -B run.py
~~~

## 0.31.0 复测核验

保留 0.30.0 存档的参赛源码、输入、生成器、编译选项、CPU 分配及轮数。使用标准 B-29 后端并在构建时设置 KUN_NATIVE_PASSES=required、KUN_PASS_TRACE=1。跨版本差异包括并行负载与机器频率的影响。

测量工具链冻结于北京时间 2026 年 12 月 18 日 18:17:28。构建前后校验了清单中的 360 个文件。独立核对 9 次正式计时的输出及中位时间，详见[复测记录](retest.json)。

| Kun 工作负载 | 0.30.0 存档毫秒 | 0.31.0 毫秒 | 前版耗时 ÷ 本版耗时 |
|---|---:|---:|---:|
| json-serde | 1,562.893 | 1,729.660 | 0.904 |
