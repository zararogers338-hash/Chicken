# Kostya 的 JSON 和 primes

[上游题库](https://github.com/kostya/benchmarks)的两个题目均以原规模运行。源按网页所示的 master 版本核对，未能固定提交哈希。这里的三方程序是本地移植，采用相同输入，未运行上游的通知服务。

| 题目 | Kun 毫秒 | Node/V8 毫秒 | C 毫秒 | Kun 峰值 KiB | Node/V8 峰值 KiB | C 峰值 KiB |
|---|---:|---:|---:|---:|---:|---:|
| primes | 225.16 | 173.65 | 29.19 | 5,016 | 60,416 | 5,280 |
| json | 4,653.87 | 881.11 | 2,435.68 | 6,576 | 455,768 | 1,354,860 |

## JSON 的解析策略

按[生成器字段和范围](https://github.com/kostya/benchmarks/blob/master/json/generate_json.rb)和[坐标均值定义](https://github.com/kostya/benchmarks/blob/master/json/test.py)，用 [generate.py](generate.py) 在运行前一次性生成相同文件。采用 Python 3.12.3 的固定随机种子 2913，保留顶层 coordinates、info、每条坐标的 x、y、z、name、opts 及缩进排版。坐标条数 524,288，文件 115,076,321 字节。完整 SHA-256 在 [json.raw.json](json.raw.json) 中。输入文件随运行生成，未打入发布包。

Kun 的普通 JSON 文档容量低于文件长度。程序以 16 KiB 读取块，跟踪引号、转义和对象边界，逐个完整对象调用 std.json.parse，按键读取浮点数，并解析去掉数组内容的根对象。分帧器只支持本题的首个数组为 coordinates、元素均为对象的模式，单条及根壳各限制为 4,096 字节。V8 使用 JSON.parse 一次读完整文件，C 使用系统 libjson-c.so.5（json-c 0.17）一次建树。三者均读取完整文件，遍历所有坐标并取均值。两种字段顺序的预检和三个均值均已核对，浮点相对容差 1e-12，绝对容差为 0，保证极小量 x 得到有效比较。

Kun 的峰值内存显著较低，主要与分帧流式处理有关。整体建树保留全量对象，支持后续随机访问。这里的结果同时包含实现策略和语言运行时的影响，不能据此断言同策略下的内存或解析吞吐排名。

## Atkin 素数筛与十进制前缀树

参照[上游 primes.py](https://github.com/kostya/benchmarks/blob/master/primes/primes.py)。三方执行完整 Atkin 筛，逐个素数向隐式十进制树插入，查询前缀 32338。筛表每字用 32 位，前缀树每个可能的十进制前缀用两位表示缺失、存在、终止三种状态，子节点下标由前缀乘 10 加数字给出。升序按层访问即可按数值递增输出。队列容量 256，适合这里的两组查询，用于更宽前缀时需要扩容。

独立检查由埃氏筛和字符串前缀判断完成。先验算 100 以内前缀 2，再核对 5,000,000 以内全部 348,513 个素数的计数及全部 9 个匹配项。逐轮输出保存在 [primes.raw.json](primes.raw.json)。

## 复现

WSL2 Ubuntu 24.04.5，AMD Ryzen 9 9955HX3D，逻辑 CPU 8。Kun 0.31.0 使用 `build --b29`，Node v24.19.0 内含 V8 13.6.233.17-node.51，GCC 13.3.0 使用 `-O3 -march=native -ffp-contract=off`。三轮独立启动，轮换顺序。计时从发起 GNU time 到取得子进程输出，包含启动、读文件、解析或计算、输出与释放，排除构建、文件生成、预检与独立校验。时间与 GNU time 的 %M 峰值 RSS 分别取三轮中位数，单项分数见 [results.json](results.json)。

安装 GNU time 和 libjson-c.so.5，确保 kun 与 node 在 PATH 内或以 KUN 和 NODE 指定绝对路径。进入本目录执行以下命令，输出将覆盖已有结果文件。

~~~sh
CPU=8 python3 -B run.py
~~~

## 0.31.0 复测核验

保留 0.30.0 存档的参赛源码、输入、生成器、编译选项、CPU 分配及轮数。使用标准 B-29 后端并在构建时设置 KUN_NATIVE_PASSES=required、KUN_PASS_TRACE=1。跨版本差异包括并行负载与机器频率的影响。

测量工具链冻结于北京时间 2026 年 12 月 18 日 18:17:28。构建前后校验了清单中的 360 个文件。独立核对 18 次正式计时的输出及中位时间，详见[复测记录](retest.json)。

| Kun 工作负载 | 0.30.0 存档毫秒 | 0.31.0 毫秒 | 前版耗时 ÷ 本版耗时 |
|---|---:|---:|---:|
| primes | 136.405 | 225.162 | 0.606 |
| json | 3,842.995 | 4,653.868 | 0.826 |
