# 从一条查询理解 Chicken 0.18

这版把 Linux 上的进程、文件和 TCP 套接字接到了坤语言。四个模块与原来的数学、字符串、CSV 和鸡器学习库一样，显式导入后使用。库函数用坤语言编写，系统调用由随包的 Linux x86-64 运行时执行。

## 第一个练习

在发行包根目录下运行以下命令，不需要安装或启动常驻服务器。

```sh
./bin/bird-service 信天翁
./bin/bird-service 绿头鸭
./bin/bird-service 乌鸫
```

程序依次打印以下三行。

```text
信天翁：5 只
绿头鸭：没有有效数量
乌鸫：没有这个鸟种
```

数据来自 [survey.csv](../examples/survey.csv)。信天翁出现两次，数量分别为 3 和 2。绿头鸭有一条记录，数量为问号。乌鸫没有记录。如果把问号换成 0，结果将是“绿头鸭：0 只”。

也可以传入自己的两列表格。第一行作为表头，第一列是鸟种，第二列是数量。示例只累计非负十进制整数。

```sh
./bin/kun run examples/bird-service.kun -- 游隼 examples/survey.csv
./bin/kun build examples/bird-service.kun ./my-query
./my-query 游隼 examples/survey.csv
```

[bird-service.kun](../examples/bird-service.kun) 中的流程如下。

1. 主程序从 `os.arg` 取得鸟种和文件名，调用 `fs.read_text` 与 `csv.try_parse` 读取、解析表格。文件或表格有问题时直接返回错误。
2. 程序在 127.0.0.1 申请临时端口，再执行 `task.fork()`。子进程继承表格数据和已监听的套接字。
3. 父进程发起 TCP 连接，传送鸟名，并调用 `net.shutdown_write` 表示请求结束。TCP 可能在一个汉字的中间分段，程序先收齐字节，随后校验 UTF-8。
4. 子进程按请求中的鸟种统计，发送结果，关闭连接后退出。父进程读取回复，用 `task.join` 回收子进程，再打印结果。

这是一问一答的本机示例。每次运行仅接收一个请求。请求和回复各限制为 256 字节，进程退出后不保留监听服务。

## 模块速查

| 模块 | 常用调用 | 手册与示例 |
|---|---|---|
| std.os | `os.arg(0)`、`os.env("HOME")`、`os.cwd()`、`os.monotonic_ms()` | [系统与时间](os.md) |
| std.fs | `fs.read_text(path)`、`fs.write_text(path, s)`、`fs.rename(a, b)` | [文件系统](filesystem.md) |
| std.net | `net.listen(0)`、`net.accept(fd)`、`net.recv(fd, n)` | [TCP 手册](net.md) · [回环示例](../examples/net-loopback.kun) |
| std.task | `task.fork()`、`task.join(pid)`、`task.pair()`、`task.send(fd, s)` | [进程与通信](task.md) · [双进程示例](../examples/tasks.kun) |

错误按各接口的返回类型显式处理。文本读取、环境查询和接收消息使用 `Result`。创建套接字、发送数据和进程控制等返回整数，负值表示错误。KFC 回收数组、字符串和记录，套接字及进程通信端点仍需手动关闭，子进程需由父进程回收。

## 编辑器和兼容范围

安装 B-29 预览 VSIX（历史归档） 后，四个模块支持补全、悬停和定义跳转。可直接运行或单步调试 [net-loopback.kun](../examples/net-loopback.kun)。需要创建子进程的代码请用运行按钮或终端。0.18 的调试器只跟踪单进程，调试模式中 fork 返回 -95。新的命令行与 VS Code 调试参数写法见[系统与时间](os.md)。

- 监听仅开放 IPv4 本机回环。客户端支持点分十进制 IPv4 和 localhost。暂不支持 DNS、TLS、IPv6 或异步网络事件循环。
- 并发模型是独立 Linux 进程和双向消息通道。可以有 32 个尚未回收的直接子进程。子进程内不支持再次创建进程。
- 文件文本读取上限为 128 KiB。新建文件和重命名都拒绝覆盖已有目标。打开和追加文件前请确认路径，程序可以按当前用户的 Linux 权限读写文件。
- 0.17 项目若将 os、fs、net 或 task 用作导入别名，升级时改用其他别名。旧可执行文件保留原有行为。使用新系统接口的字节码要交给 0.19 的 `bin/kun run`、`bin/chicken run` 或 `seed/egg-system`。独立 ELF 已内置运行时。

## 运行时与复建

保留原初之卵 `seed/egg` 和 `seed/compiler.cvm`。两者仍可重现底层编译器。新系统能力由 `seed/egg-system` 和原生应用模板 `seed/egg-app` 提供。0.19 的两个系统运行时使用相同的汇编和 C 接口源码，依赖 glibc 2.34 以上版本。原有字节码 CHV1 与目标文件 CHO1 的记录格式不变。FREADN 在扩展运行时保留一段服务编号，详细约定在 [语言规格](language.md) 中。

```sh
./bin/egg doctor
sh build-system.sh --check
sh build-stdlib.sh --check
./tests/test.sh
```

日常编译和运行使用随包提供的程序。校验系统运行时的汇编重建需要 GNU as、ld、C 编译器及 SQLite 与 PCRE2 的开发头文件。修改系统汇编后，在 Linux 源码副本中执行 `sh build-system.sh --refresh`。修改库后执行 `sh build-stdlib.sh --refresh`，再运行 `./reproduce.sh` 更新工具和示例。完整测试还使用 Python 3、Linux /proc、回环 TCP 和可选图形测试依赖。不要使用旧版扩展运行需要 0.18 新模块的程序。
