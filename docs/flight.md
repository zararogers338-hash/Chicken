# 0.23 联合示例 · 两条航线

从发行包根目录进入终端。预编译程序适用于 Linux x86-64 或 WSL2 的 Ubuntu 24.04，使用 glibc、libm.so.6 和 libffi.so.8。运行预编译程序无需 Python。

```sh
./examples/flight/flight
```

也可以直接运行源码，再编译一个自己的版本。

```sh
./bin/kun run --opt-stats examples/flight/main.kun
./bin/kun build -O examples/flight/main.kun ./my-flight
./my-flight
```

标准输出如下。开启 --opt-stats 时还会在标准错误中按源码单元显示优化统计。

```text
游隼 13000.0 米
信天翁 5000.0 米
总航程 18000.0 米
```

## 数字从哪里来

示例假设两只鸟各飞了一段直线。把东西和南北方向的位移看成直角三角形的两条直角边，单位为千米。信天翁的两条边是 3 和 4，直线距离为 5 千米。游隼的两条边是 5 和 12，直线距离为 13 千米。换成米后相加，结果是 18000 米。数据为演示输入，未使用真实追踪器。

## 沿着程序读一遍

1. 在 [main.kun](../examples/flight/main.kun) 里，入口创建两个协程。信天翁先启动，挂起等待 80 毫秒。游隼不需要等待，先报告结果。入口等待第一个任务时，事件循环仍会推进第二个任务。
2. 获取结果时，程序调用 [metrics.kun](../examples/flight/metrics.kun) 导出的 metres 函数。外部只传数值，模块内部创建 Track 结构体。Track 实现 Distance 接口，泛型函数 `measure<T: Distance>` 能使用 length 方法。
3. length 方法经 std.ffi 调用系统数学库的 hypot。成功或失败都先释放绑定、关闭库再返回。调用者用问号传播失败。在成功路径上，闭包捕获换算系数 1000，把千米换成米。
4. 开启 -O 后，每个模块都在生成目标文件之前单独优化。可用 `./bin/kun ir -O examples/flight/main.kun` 查看基本块、控制流与源码位置。

这四部分可分别在 [对象和闭包](abstractions.md)、[协程](async.md)、[优化](optimizer.md)、[外部函数](ffi.md) 手册中查阅。异步任务需要等待时才让出执行权，外部 C 函数在当前线程同步执行。调用长时间阻塞的 C 函数会影响同一事件循环中的其他任务。

在源码根目录执行 `sh tests/flight23.sh`，比较未优化、启用溢出检查与优化、原生 ELF 和字节码四种路径的输出。
