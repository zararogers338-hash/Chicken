# 轰炸鸡 Preview 14 · 通用后端和运行时

Linux x86-64 / WSL2，版本 0.29.0-preview.14。入口为 `./bin/kun build --b29 --opt-stats example.kun ./app`。原始四图符、CHV1、普通 `-O` 和默认堆布局仍可用。新 API 也能在 VM 中使用。

## 六处改动

| 问题 | 实现 | 验证与适用范围 |
|---|---|---|
| 通用标量代码频繁进出解释与栈操作 | [扩展循环分析与寄存器代码生成](scalars2914.md)。支持无数组浮点、变步长、动态边界、可验证短路和部分提前退出。保留专用商余和倒数乘法路径。动态写入按 32 单元分块，首次写入时留存旧值 | [102 次 VM 对照](../tests/scalars2914.py)。编译时看 scalar_regions、dynamic_loops、kept_reciprocal。未知调用或不安全控制流会退回原路径 |
| 调用和递归开销 | [内联与帧精简](calls2914.md)。小分支和部分数组访问器可内联，纯标量递归可使用精简帧，受限尾调用改用回边 | [调用测试](../tests/calls2914.py)。参数求值顺序、栈上限和报错位置仍是约束 |
| 位运算和字节存储 | [std.bits](../stdlib/kun/bits.kun) 的 11 个无符号操作有纯坤定义和 CHN3 快路径。[std.buffer](../stdlib/kun/buffer.kun) 的每个存储单元可放 8 字节 | [字节测试](../tests/bytes2914.py)。旧 array(byte,n) 仍然使用一字节占一单元的兼容布局 |
| 局部对象成本 | [标量替换](../tools/kun_sroa.py) 跟踪字段写入、引用字段及可证明不变的局部别名。若对象逃逸、重绑定或要观察内存，保留原布局 | mutable_records、managed_records 和 removed_records 记录优化结果。动态派发和已逃逸对象仍有运行成本 |
| 堆容量和大对象 | [独立 24 MiB 堆配置](heap2914.md)，移开对象起点位图，扩充分箱，拒绝混合 ABI 链接。默认配置保持原有约 4 MiB 托管对象区 | [大堆测试](../tests/heap2914.py)。独立安装生成，不会自动切换已有项目。空堆单数组最大 3,145,720 个单元 |
| 字符串、正则和批量 I/O | [字符串输出](../seed/io2914.inc) 使用 8192 字节块。文件和服务包使用 [SSE2](../seed/blocks2914.inc) 每轮处理 8 个单元并逐项校验。正则包复制使用连续内存，[PCRE2 编译缓存](../seed/regex19.c) 保留最近 16 项 | 匹配键包含原始字节、长度与选项。保留匹配上限和 Unicode 检查，语法错误不入缓存。打印不跨调用缓冲，部分写入后不从头回放 |

数值区段仍使用 GCC 和 GNU binutils。标量快路只在所有检查通过后提交。数组快照会带来内存开销，跳转复杂、存在潜在别名或源代码需要堆统计时会放弃部分优化。可用 `KUN_B29_NUMERIC=off` 或 `KUN_B29_BUILTINS=off` 在构建时关闭相应优化以定位差异。编译统计按静态位置计数。

## 直接使用

~~~sh
./bin/kun build --b29 --opt-stats examples/flags2914.kun ./flags
./flags
~~~

[示例](../examples/flags2914.kun) 创建 100 万字节的缓冲区，设置末字节的两个位，回收后读回。应依次输出 1000000、125000、132、2。缓冲区与它的别名共享底层存储，索引从零开始。

- `bits.band`、`bor`、`bxor`、`bnot`、`shl`、`shr`、`rol`、`ror`、`popcount`、`clz`、`ctz` 的输入和返回值为 uint。移位和旋转位数对 64 取余，右移补零。输入为 0 时前导和尾随零计数均为 64。
- `buffer.make(n)`、`pack(bytes)`、`len(b)`、`get(b,i)`、`set(b,i,x)`、`fill(b,x)`、`copy(b,offset,dst,count)`、`write(b,fd)` 以字节为单位。负长度产生无效块，len 和越界 get 返回 -1。set、fill、copy 的非法参数返回 false，写入值须在 0 到 255 之间。write 返回总写入字节数，失败返回 -1，失败前可能已经写出前缀。底层 words 和 size 不应由业务代码自行修改。
- [三个百万元素数组](../examples/million2914.kun) 需要大堆。默认安装的二进制和旧工程保持原样。在新目录生成工具链后，示例计算结果为 1000001000000.0。

~~~sh
python3 -I -B tools/kfc_profile.py ../kun-large
../kun-large/bin/kun build --b29 --opt-stats examples/million2914.kun ./million
./million
~~~

## 构建与回归

在源码根目录运行 `sh reproduce.sh` 和 `sh tests/test.sh`。Windows 文件管理器通常无法保留 ZIP 中的 Linux 可执行权限，建议在 WSL 里用 unzip 解包。依赖和命令见项目说明。

完整回归日志（历史归档） · 八套成绩（历史归档） · 测试边界与复测方法（历史归档） · 三种指令集上限的 PolyBench 输出检查（历史归档）

最后一次兼容修正只针对已单独汇编的参考输入。重新生成的 CHV1 与输入字节完全一致时，参考入口也能恢复同一张控制流图。常规编译路径没有改动。计时构建与发行构建的文件指纹分别见 measured.sha256（历史归档） 和 compiler.sha256（历史归档）。重建检查（历史归档）逐项比较 72 组程序的最终可执行文件。
