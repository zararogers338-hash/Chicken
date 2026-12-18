# 轰炸鸡 Preview 5 · 类型化 SSA 与相邻数组访问

**Chicken / Kun / Egg 0.29.0-preview.5**　Linux x86-64 / WSL2 Ubuntu　2026-12-18

对比 V8 的离线成绩单（历史归档） · 实测方法（历史归档） · [验证日志](verification.txt)

## 复现上版的峰值题

在当前发行包根目录运行。两次输出都应为 88881。

```sh
KUN_B29_EXPLAIN=1 ./bin/kun build --b29 --opt-stats benchmarks/preview4/peaks.kun ./peaks
./peaks
KUN_B29_WINDOWS=off ./bin/kun build --b29 --opt-stats benchmarks/preview4/peaks.kun ./slow
./slow
```

[原程序](../benchmarks/preview4/peaks.kun)从 0 开始，沿着 `i + 2 < n` 循环。比较中间元素与两侧，严格大于两个邻居才累计一次。Preview 4 在处理上界时放弃优化。本版会识别出结束位置为 n−2、访问偏移为 [0, 2]、步长为 1。开启诊断可查看 work 的 path=stream、trim=2、windows 中的偏移区间，以及 memory_versions、forwarded_loads 和 read_only。正式计时使用可变输入，所以不会每次返回同一个答案。

## 三项架构改动

1. **标量 SSA 与类型。** [类型分析器](../tools/b29_types.py)区分有符号、无符号、浮点、布尔以及尚未解释的位模式。在受保护的计数循环中，φ 节点记录首次进入和上轮写回的值。只有整个表达式都能安全求值，才能删除其计算。保留计数器步进、异常语义、浮点顺序和未知的初始值。详见[标量分析说明](ssa295.md)。
2. **访问范围。** [循环分析器](../tools/b29_eqopt.py)通过受检语义证明上界变换。[内存分析器](../tools/b29_memory.py)分别记录每个数组的最小和最大偏移。对起点 S、排他结束位置 E 和偏移范围 [L,H]，进入优化循环前验证 S+L ≥ 0 且 E+H ≤ 数组长度。单独核验原始循环边界、数组存活、临时根栈、别名可能造成的影响和最后一次条件判断。任一条件无法保证，就在写入前回到原指令。
3. **有序读写与分支。** 数组参数即使名称不同，也可能指向同一个对象。将潜在别名放在同一内存版本中，发生写入就使之前的读取失效。仅在局部定义仍有效时复用相同地址的值，分支合流处清空可用值，不跨迭代挪动写入。相邻比较足够简单、涉及的读取均已证明安全时，[发射器](../tools/b29_stream.py)可以把条件加一转成比较结果累计，保留有符号溢出检查。无法证明安全的短路仍按原顺序执行。

### 为什么检查数组还不够

开发中发现过一个反例。第一个数组长 6，第二个数组长 5，从 i=1 开始，条件为 `i < len(a) && i < len(b)`，循环体读 `b[i-1]`。在 i=5 时仍可以读 b[4]，但循环必须退出。修复后另行检查第二个长度条件，不能从访问范围推断循环上界。[跨模块回归用例](../tests/analysis295.py)将这种情况和交换两个参数、同一数组传两次一起验证。

## 验证与诊断

```sh
./bin/kun build --b29 --opt-stats benchmarks/preview5/typed.kun ./typed
./typed
KUN_B29_TYPES=off ./bin/kun build --b29 --opt-stats benchmarks/preview5/typed.kun ./plain
./plain
python3 -I -B tests/scalar295.py
python3 -I -B tests/window295.py
python3 -I -B tests/analysis295.py
python3 -I -B tests/scalar-fuzz295.py
```

标量示例（历史归档）的两次结果均为 84999150000、1249975000、18446744073709548416。开启类型分析后共选中 3 个类型化循环，记录 6 个 φ 节点，折叠、恒等化简和常量传播各 1 次。开关原始记录（历史归档）只列出编译统计和输出，不代表计时结果。

| 编译期选项 | 作用 |
|---|---|
| KUN_B29_TYPES=off | 停用新增的标量类型与区间传播 |
| KUN_B29_WINDOWS=off | 停用相邻下标分析和相应的条件更新 |
| KUN_B29_MEMORY=off | 保留访问边界验证，关闭加载值复用 |
| KUN_B29_STREAM=off | 停用整套多步数组生成路径 |
| KUN_B29_EXPLAIN=1 | 将循环计划和回退原因写入标准错误 |

`window_loops` 是选中的偏移循环数，`memory_accesses` 是记录的静态访问位置数，`memory_versions` 是各路径的初始版本与写入产生的版本总数。另有 `read_only_loops`、`forwarded_loads` 和 `predicated_updates`。这些计数表示生成代码的位置，实际运行可能因保护条件失败而回退。

## 适用范围

主要支持已核验的单位递增整数循环，以及 i、i±常量、常量+i 形式的下标。偏移绝对值上限为 65535，动态步长、复杂控制流、未确认的调用或未知布局可能回退。没有假设任意数组指针互不相同。SSA 仍局限于受支持的标量循环，内存分析限于当前循环体，尚未实现通用跨函数 SSA、任意别名分析或等价图饱和。保持四图符、CHV1、CHO1、KFC 2.0 与旧版运行方式。

## 新增回归

- [窗口测试](../tests/window295.py)包含 19 个内核、1,601 组输入，分别执行普通与受检模式的虚拟机和 B-29，共 6,404 次。核对 Python 独立答案、标准输出、退出码和两条执行路径的原始错误文本，覆盖越界、溢出、别名、空区间、提前退出和写入次序。
- [标量边界测试](../tests/scalar295.py)包括 12,600 组样本。另用[随机标量差分](../tests/scalar-fuzz295.py)对 25,000 组表达式尝试优化，针对生成候选的部分执行 48,966 次原指令与 SSA 候选求值对照。
- 旧版测试保留 203 组标量与 1,920 组数组差分，另用种子 2951218 验证最长回文子序列、柱状图最大矩形和可拆一堵墙的迷宫。参见[实跑记录](verification.txt)。
