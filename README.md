# Chicken · 鸡语言

**🐓 🐔 🐤 🏀** 是 Chicken 核心源码的四个图符。它们分别代表四进制的 0、1、2、3。用这套指令可以写出编译器；用编译器生成的工具，又可以重新编译这套工具。

Chicken 0.31.0 还提供高层语言 **Kun（坤）**、包管理器 **Egg** 和 x86-64 原生后端 **B-29（轰炸鸡）**。目标平台为 Linux x86-64，Windows 用户可在 WSL2 中运行。

[下载 0.31.0](https://github.com/zararogers338-hash/Chicken/releases/tag/v0.31.0) · [从源码构建](BUILDING.md) · [语言规格](docs/language.md) · [自举记录](docs/0.31.0.md) · [全部跑分](benchmarks/README.md) · [MIT 许可](LICENSE)

## 同一套工具，两种写法

这段[四图符源码](examples/three.ch)输出数字 3。前三行各给当前单元加一，第四行输出这个数。

~~~text
🐓🐓
🐓🐓
🐓🐓
🐓🐤
~~~

日常开发可以直接使用 [Kun](docs/kun.md)。下面是发行包自带的 [examples/add.kun](examples/add.kun)。

~~~text
fn add(a: int, b: int) -> int {
    return a + b
}

fn main() {
    let answer = add(20, 22)
    println(answer)
}
~~~

## 快速开始

不安装 Python 就想运行和重建编译器，选[原生版](https://github.com/zararogers338-hash/Chicken/releases/download/v0.31.0/Kun-Chicken-0.31.0-native-linux-x86_64.zip)。需要扩展语法、项目导入、Egg、编辑器、JIT 和 SIMD 等能力，选[开发版](https://github.com/zararogers338-hash/Chicken/releases/download/v0.31.0/Kun-Chicken-0.31.0-linux-x86_64.zip)。开发版的扩展后端仍需要 Python。

使用 unzip 解压任一发行包，进入解压后的目录。构建应用需要 GNU binutils。

~~~sh
./bin/kun --version
./bin/kun doctor
./bin/kun build --b29 examples/add.kun ./add
./add
~~~

预期输出为 `42`。从 Git 克隆时请先[执行原生自举](BUILDING.md#最小重建)，再使用 `build/toolchain/bin/kun`。

## 让编译器重新编译自己

~~~sh
./bin/kun bootstrap --full ./fresh
(cd fresh && sha256sum --quiet -c SHA256SUMS)
cmp fresh/stage1/kun-chn3 fresh/stage2/kun-chn3
~~~

0.31.0 在不使用 Python 的自举路径上重建了 9 个程序，连续两代逐字节一致。原生版仍使用种子虚拟机、初始编译器字节码、预生成的引导材料和宿主 C/汇编工具。开发版另可用 --extended 验证扩展路径的 5 个坤工具。[查看验证边界](docs/0.31.0.md)

| 组件 | 坤语言源码 |
|---|---|
| Feed 级优化 | [kun-feed-opt.kun](src/kun-feed-opt.kun) |
| 控制流与中间表示 | [kun-ir.kun](src/kun-ir.kun) |
| SSA、类型与值域分析 | [kun-ssa.kun](src/kun-ssa.kun) |
| 等价图优化 | [kun-egraph.kun](src/kun-egraph.kun) |
| CHN3 原生代码生成 | [kun-chn3.kun](src/kun-chn3.kun) |

## 实际应用

[排班冲突检查](docs/planner2918.md)从中文 CSV 读取排班，检查跨午夜与跨年重叠，汇总每人的去重工时。开发版目录中可运行以下示例。示例故意包含两对重叠，退出码 1 表示发现冲突。

~~~sh
./bin/kun run examples/planner2918.kun -- examples/planner2918.csv
~~~

## 性能实测

| 0.31.0 开发版扩展后端 | 规模 | 快于 V8 | 快于 C / GCC |
|---|---:|---:|---:|
| [八套程序横评](benchmarks/0.31.0/eight/README.md) | 81 组输入 | 51 / 81 | 6 / 81 |
| [PolyBench/C 主测](benchmarks/polybench/README.md) | 34 组，12 轮 | 30 / 34 | 4 / 34 |
| [PolyBench/C 独立复查](benchmarks/polybench/repeat.csv) | 34 组，20 轮 | 29 / 34 | 4 / 34 |

八套横评中有 40 组适配、4 组仅测一轮。PolyBench/C 采用 30 个 SMALL 内核并增加 4 个 MEDIUM 规模，计时不含编译和启动。两类实验不相加。以上是本地实现的对照结果，不代表官方排行。

0.30.0 和 0.31.0 在核验的 72 组编译输入和 34 组 PolyBench 组合上分别生成相同的 ELF。此次变化主要体现在编译器与自举过程。四份旧版源码使用 0.31.0 扩展后端重新编译，用时中位数下降约 32.5% 至 46.9%。

[查看全部得分、原始数据和复测方法](benchmarks/README.md) · [下载八套明细 CSV](https://github.com/zararogers338-hash/Chicken/releases/download/v0.31.0/Chicken-0.31.0-eight-suites.csv) · [下载 PolyBench 主测 CSV](https://github.com/zararogers338-hash/Chicken/releases/download/v0.31.0/Chicken-0.31.0-PolyBench-main.csv) · [下载独立复查 CSV](https://github.com/zararogers338-hash/Chicken/releases/download/v0.31.0/Chicken-0.31.0-PolyBench-repeat.csv)

## 许可

本项目自有代码与文档按 [MIT](LICENSE) 发布。PolyBench/C 等外部材料保留各自的[授权与署名](THIRD_PARTY.md)。
