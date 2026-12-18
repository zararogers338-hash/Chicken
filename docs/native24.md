# 0.24 · 从栈式字节码到 x86-64 寄存器

0.25 的新增优化见[字典](maps25.md)、[JSON](json25.md)和[编译器](compile25.md)。

## 体验新后端

在 Linux x86-64 或 WSL2 的 Ubuntu 终端进入发行包根目录。构建需要 Python 3.10 以上版本和 GNU binutils 中的 as、objcopy。已构建的程序不依赖它们。

```sh
./bin/kun build --opt-stats examples/acceleration.kun ./accel
./accel
./bin/kun ir -O examples/acceleration.kun
```

[示例](../examples/acceleration.kun)把 0 到 9999 的整数逐一配成点 (i, i+1)，累加两个坐标各自的平方。最终结果为 666666670000。统计里可以看到一个临时记录拆成两个局部数值，两次 square 调用发生内联。运行 `./bin/kun build --opt-stats benchmarks/arithmetic.kun ./count` 则可以看到循环中的两个局部变量提升到寄存器。

| 命令 | 执行方式 |
|---|---|
| `kun run file.kun` | 解释执行 CHV1，符合条件的单文件编译结果可缓存 |
| `kun run -O file.kun` | 优化后的 CHV1，仍是虚拟机 |
| `kun build file.kun output` | 使用兼容的 CHN2 原生后端 |
| `kun build -O file.kun output` | 对 Kun 和 HCL 启用优化并优先使用 CHN3 寄存器后端 |
| `kun build --opt-stats file.kun output` | 在上一路径基础上，把各阶段统计写入标准错误 |
| `KUN_NATIVE_BACKEND=legacy kun build -O file.kun output` | 保留新版 IR 优化，强制使用 CHN2 便于比较 |
| `KUN_NATIVE_BACKEND=register kun build -O file.kun output` | 强制 CHN3，缺少汇编工具时报错 |

默认自动模式若缺少 as 或 objcopy，会回退到 CHN2。检查 --opt-stats 的最后一行即可确认实际后端。手写 .ch 或 .feed 文件仍采用原有编译方式。诊断、单步与跟踪保留虚拟机路径。Egg 项目可以使用 `egg build -O`。

## 一次加法为何变快

以局部整数加一为例。0.23 的机器码为每个 CHV1 记录留出 64 字节。执行普通有符号加法时，运行时先弹出两个操作数，相加并检查溢出，再把结果写回值栈。在 0.24 中，[寄存器后端](../tools/kun_native.py)先对连续指令计算需要的输入数、峰值栈深和输出数，再分配最多六个通用寄存器。段内可以把上一条指令的结果直接当成下一条指令的输入。

- 常见的加载、存储、比较、条件跳转、整数和浮点加减乘除直接生成本机指令。寄存器用尽、出现调用或控制流汇合时，将需要保留的值写回。非常规的转换、文件、设备、系统与部分其他操作仍走运行时。
- 有符号溢出、除零、无效浮点值、数组和栈边界都保留检查。出错时跳转到原有错误处理代码。
- 对只有单一入口、单一条件退出、固定局部槽、无函数调用和未知内存写入的短循环，编译器能把局部量跨循环迭代保留在寄存器中。不能证明这些前提时使用通用代码。
- 跨模块链接仍使用 CHO1，链接完成后才分配本机地址。代码生成器只将已验证的数值、指令和内部标签写入汇编文件，应用中的任意符号名和字符串都不会成为汇编器指令。

## 对象、内存和垃圾回收

[小函数与临时引用](inline.md)介绍了标量叶函数内联、相邻局部读取转发及冗余 KFC 根重置消除。[逃逸分析](escape.md)介绍了针对单文件 Kun 中局部记录的保守标量替换。编译器先用原有 HCL 类型检查器验证程序，候选改写也需要通过同一个检查器。对象一旦被传递、修改、存入另一个对象或可能影响可观察的 GC 行为，就保留原来的堆分配。

[容器快速路径](../seed/collection24.c)识别编译器保留的列表、映射和字符串比较操作。仅在单编译单元 Kun 具有匹配的类型声明、方法入口和合适的运行时布局时启用。直接处理标量 List 的 len、push、get、set 和 pop，标量值 Map 的常规查询和更新，以及哈希探测和字符串比较。涉及扩容、重建哈希表、越界或不满足保护条件时，交还原先的类型化函数。数组和字符串保留原先的内存布局，KFC 的对象与根追踪格式不变。

JSON 的结构校验、字节索引和临时内存另见 [JSON 优化](json24.md)。处理的仍是每一次输入，没有缓存上一份文档的解析结果。

## 统计字段

| 字段 | 含义 |
|---|---|
| records、fields、reads | 被拆开的记录数、替代字段数、改写读取位置数 |
| inlined、scalar_slots | 内联调用点及消除的临时槽数 |
| clean_resets、forwarded | 证明可省略的根重置及转发读取数 |
| register_ops、groups | 编译进寄存器段的静态操作数和段数 |
| promoted_loops、promoted_locals | 跨迭代保留局部量的循环数和槽数 |
| collection_sites | 带有容器或字符串快速路径的调用点数 |

这些是编译结果统计，不是 CPU 实际退休的指令数。每个调用点会被执行多少次还取决于输入。

## 产物与复建

CHN3 文件仍携带 CHV1 和完整性校验，原生区改用紧凑的偏移表及变长代码。启动时检查字节码、长度、完整性和偏移范围，内存映射先可写、再只读可执行。校验只用于检测意外损坏，不提供身份认证。请只运行可信文件。

工具链新增两个 C 源文件，重建系统运行时需要上一版的 GCC、binutils、libffi-dev、libsqlite3-dev、libpcre2-dev。编译普通应用无需 C 编译器。原初之卵及种子编译器保持不变。0.24 的标准库 JSON 新增系统通道，需使用配套的 egg-system 和 egg-app。升级时建议采用整套发行包。

模拟复查可运行 `python3 -I -B tests/register-diff24.py`、`sh tests/native24.sh`、`sh tests/inline24.sh` 和 `sh tests/sroa24.sh`。基准方法与原始时间见性能报告（历史归档）。
