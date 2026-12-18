# 授权和第三方材料

Chicken、Kun、Egg 及本项目自有的源码和文档采用 [MIT 许可证](LICENSE)。随附第三方材料沿用各自原有条款。仓库中的程序名称仅标识所测的项目或实现。

| 材料 | 来源及声明 |
|---|---|
| PolyBench/C 4.2.1 beta 内核、头文件和移植所用的输入 | [Ohio State University 的原始许可](benchmarks/preview13/LICENSE.txt)及[作者名单](benchmarks/preview13/upstream/AUTHORS) |
| Brainfuck 输入 bench.b、mandel.b | [Kostya 原始声明](benchmarks/0.31.0/eight/kostya/LICENSE.inputs) |
| PLB 的 Canada JSON 数据 | [原始许可](benchmarks/0.31.0/eight/plb/canada/LICENSE.data) |
| PLB2 的数独样例 | [原始声明](benchmarks/0.31.0/eight/plb2/NOTICE) |

各基准目录的说明记录上游位置与本地适配。AWFY 复测使用的上游 JavaScript 源码由测量脚本另行准备。GCC、GNU binutils、Node.js、Python 和运行时依赖由主机提供。使用者可在[测试入口](benchmarks/README.md)查看运行条件、计时方法和限制。
