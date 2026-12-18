# Benchmarks Game · 十项大输入复测

[上游题目](https://benchmarksgame-team.pages.debian.net/benchmarksgame/)的十项均按性能测试的大输入运行。[九道重合题](plb.json)还分别使用了 PLB 的输入尺寸。这里测试单线程本地实现，部分程序和官方提交规则存在差异。

| 题目 | Game 输入 | 实现与校验 |
|---|---:|---|
| [binary-trees](binarytrees.kun) | 21 | 按深度展开对象类型，实际建树、遍历和累计。堆容量限制下，大树拆为多棵 11 层子树，保留一棵子树至末尾，再累计其余子树。节点总数一致，原版要求的整棵大树同时存活未实现，不能据此比较标准 GC 成绩。 |
| [fannkuch-redux](fannkuch-redux.kun) | 12 | 逐个处理 479001600 个排列，校验和 3968050，最大翻转次数 65。本轮三方完整结束。 |
| [fasta](fasta.kun) | 25000000 | 按 60 列换行输出三段序列，核对 254166745 字节的完整输出。 |
| [k-nucleotide](knucleotide.kun) | 25000000 | 流式读取第三段，输出单字母、双字母和五个查询序列的全部次数。采用滚动编码和定长计数，省略了上游规定的通用哈希表工作量和百分比排版，不能用来判断通用字典速度。 |
| [mandelbrot](mandelbrot.kun) | 16000 | 50 次迭代上限，输出并核对完整 PBM 位图。 |
| [n-body](nbody.kun) | 50000000 | 五体系统，初始能量和末能量按 5×10⁻⁹ 绝对误差核对。三方以相邻步的距离作为初值，四轮牛顿法计算平方根，因此与直接调用 sqrt 存在舍入差别。 |
| [pidigits](pidigits.kun) | 10000 | 手写以 10⁷ 为基的多精度流式算法，输出裸数字，并与 [P13 的独立 Machin 参考前缀](pi10000.txt)逐位比较。 |
| [regex-redux](regex/README.md) | 5000000 | 使用三种语言的正则接口。Kun 按安全边界分块，其余整文处理，九组匹配和三个长度核对独立参考。 |
| [spectral-norm](spectral-norm.kun) | 5500 | 双精度幂迭代，核对数值。 |
| [reverse-complement](reverse-complement.kun) | 25000000 | 先定位记录，再倒序分块读取可寻址的标准输入。Kun 通过 [offset.c](offset.c) 仅调用 lseek，互补、倒序及换行均由 Kun 执行。核对完整输出。 |

计时包含进程启动、运行及输出，除正则组外使用 GNU time 采集 RSS。binary-trees 21、fannkuch-redux 11/12 和 mandelbrot 16000 各保留一轮，长耗时单次结果只用作观察。其余主表项测三轮。部分题目在不同核心并行测试。原始值见 [raw](raw/)。输出和对象构造试验见[六轮开关对照](../features.json)，另外比较了动态派发、短数组和谱范数。主表为直接缓冲写入。P18 可在 KFC 的临时空间批量构造不逃逸记录图，按相对边逐字段读取。其结果不能外推到长期存活的树。

## 复测

按总说明配置环境，在报告根目录依次运行。构建器会把 @N@ 换成当前参数。FASTA 用于生成其他题的输入时，生成过程在计时外。独立构建均写入临时目录。

~~~sh
python3 -I -B game/run.py binarytrees 16 15 18 21
python3 -I -B game/run.py fannkuch-redux 26 10 11
python3 -I -B game/check12.py fannkuch-redux 26 12
python3 -I -B game/run.py fasta 30 250000 2500000 5000000 25000000
python3 -I -B game/dna.py knucleotide 250000 2500000 25000000
python3 -I -B game/run.py mandelbrot 28 1000
python3 -I -B game/run.py mandelbrot 24 5000
python3 -I -B game/run.py mandelbrot 24 16000
python3 -I -B game/run.py nbody 26 500000 5000000 50000000
python3 -I -B game/run.py pidigits 4 4000 8000 10000
python3 -I -B game/run.py spectral-norm 20 2000 4000 5500 8000
python3 -I -B game/rev.py reverse-complement 25000000
~~~

正则题另见 [regex/README.md](regex/README.md)。

由于初测末段与另一次复查短时共用逻辑核心，反向互补及 Mandelbrot 5000 档三方全轮均单独重新运行，首次记录保留在 [overlap](../overlap/)。
