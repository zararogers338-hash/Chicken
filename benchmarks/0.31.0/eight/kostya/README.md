# Kostya Benchmarks · 实际程序与内存

依据 [kostya/benchmarks](https://github.com/kostya/benchmarks) 的程序定义做三方移植。五类程序、六项测试。每项按启动新进程起至输出结束计时，含输入加载。三轮轮换顺序，列出中位数和进程峰值 RSS 的中位数。上游使用通知点单独测内核时间、基线与内存增量。本次用 GNU time 的 %M 记录整进程峰值 KiB，两套口径不可互换。未测功耗。

- [Brainfuck](brainfuck.kun) 读取真实的 [bench.b](bench.b) 和 [mandel.b](mandel.b) 两个程序。来源为[上游输入](https://github.com/kostya/benchmarks/tree/master/brainfuck)，保留[许可](LICENSE.inputs)。三方解释器合并连续操作，建立循环跳转，识别清零。安静模式输出长度和 Fletcher-16，依次得到 27 / 23280 和 6240 / 11962。
- [Base64](fresh.kun) 每轮新分配编码与解码缓冲区，每轮先编码再解码 131072 个字节，共 8192 轮。核对字节数、抽样累加及末轮全部数据。原版把编码与解码分开计时。正式计时只使用 fresh 版本。
- [矩阵乘法](matmul.kun) 使用 1500 阶、系数 1 和 2，两输入按 250 阶分块生成。核对矩阵中心与全矩阵元素和。
- [质数树和 JSON](extra/README.md) 是完整规模的两项适配。三方都处理 524288 条坐标记录，轰炸鸡逐对象读取，V8 与 C 整体建树。内存差距与数据保留方式有关。

在报告根目录依次运行以下命令。子目录的生成和计时脚本见[对应说明](extra/README.md)。

~~~sh
python3 -I -B kostya/run.py bench.b mandel.b fresh matmul
~~~

[汇总文件](results.json)和[逐轮记录](raw/)包含三方结果。

正式版固定 bench.b 和 matmul 使用 CPU 16，mandel.b 使用 CPU 28，Base64 使用 CPU 30。每项均保留三轮完整结果。
