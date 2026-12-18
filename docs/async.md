# 坤语言协程与事件循环

从 0.21 开始，可以用 `async fn` 定义协程，`spawn` 启动任务，`await` 等待结果，`yield` 主动让出执行权。多个任务在同一个 Linux 进程内轮流执行。适合同时等待几个定时器或网络事件。需要把计算分发到不同 CPU 核心时可使用 [std.task](task.md)。

## 试一次并发等待

在发行包根目录中执行以下命令。

```sh
./bin/kun run examples/async.kun
./bin/kun build examples/async.kun ./observers
./observers
```

[示例源码](../examples/async.kun)启动两名观测员。信天翁任务先启动，需要等 80 毫秒。游隼任务只需等 0 毫秒。入口先等待信天翁任务，等待期间游隼任务仍可先完成。一般能看到以下输出。

```text
开始 信天翁
开始 游隼
完成 游隼
完成 信天翁
观测总数 5
```

下面的短程序演示如何让两个任务确定性交替打印。结果是 `ABABAB`。

```text
import std.async

async fn tick(label: string) {
    let i = 0
    while i < 3 {
        print(label)
        i = i + 1
        yield
    }
}

async fn main() {
    let a = spawn tick("A")
    let b = spawn tick("B")
    await a
    await b
    println()
}
```

## 调度规则

- `async fn` 的参数、局部变量、程序计数器与返回值保存在任务自己的帧中。两个同时运行的 tick 各有自己的 i。函数可以调用普通同步函数。
- `let a = spawn tick("A")` 先求出参数并把任务排入队列，立即得到句柄。当前任务继续执行，直到遇到挂起点或结束。单独一行 `spawn tick("A")` 也可以，整个事件循环会等所有已启动的任务完成。
- `yield` 让当前任务重新参加下一轮调度。调度器从上一次运行的任务之后开始按创建顺序寻找就绪任务，扫描到队尾会回到队首。
- `let n = await a` 挂起当前任务，等 a 完成后恢复并读取结果。同一作用域可以多次等待同一句柄，结果不会重新计算。`await tick("A")` 相当于启动后立即等待。要重叠多个等待，请先 spawn 各个任务，再逐个 await。
- `return` 只结束当前任务。`exit` 会终止整个进程。无限计算循环若没有挂起点，其他任务也无法执行。
- 推荐明确写出 `import std.async` 和 `async fn main()`。编译器会为协程程序自动添加缺失的 std.async 导入，也允许直接在无参的 `fn main()` 内使用上述语法。入口函数不能返回值。std.async 会同时引入 [std.os](os.md)。

## 定时器与 I/O 就绪

| 写法 | 结果与用法 |
|---|---|
| `async.now()` | 读取单调时钟的毫秒值，适合计算经过时间 |
| `await async.sleep_ms(ms)` | 挂起当前任务至少 ms 毫秒，无返回值。零毫秒也会让出执行权 |
| `let r = await async.readable(fd, ms)` | 等待 Linux 描述符可读、挂断或发生错误 |
| `let w = await async.writable(fd, ms)` | 等待 Linux 描述符可写或发生错误 |

等待时长使用 int，范围为 0 到 2147483647 毫秒。负值或超范围时程序报告错误并退出。就绪调用返回 int，1 表示可以尝试后续操作，0 表示超时，-9 表示无效描述符。描述符编号范围为 0 到 1023。连接关闭时也可能出现可读事件，需要继续用 [std.net](net.md) 处理空串或错误。std.task 的消息端点为专用句柄，不能传给这些就绪调用。

运行 `./bin/kun run examples/async-network.kun` 即可检查本机 TCP 通信。[网络示例](../examples/async-network.kun)中读任务先等待可读事件，写任务暂停 20 毫秒后发送一只四字节的鸡。读任务收到就绪通知，接着取走数据。所有端点在程序结束前显式关闭。

```text
🐔
已发送字节数 4
```

普通的 os.sleep_ms、net.accept、net.recv、net.recv_exact、HTTP 请求或数据库操作仍是同步调用。就绪通知只描述当前这一刻，不能保证任意长度的操作都立刻完成。示例中的 net.recv_exact 在首次就绪后仍可能等待后续字节。开发实际服务时应限制每次读写量，设置网络超时，不要让多个任务争用同一描述符。协程之间也不会自动转移描述符所有权。

## 实现与当前边界

- 编译时，`tools/kun_async.py` 将协程改写为普通的、带类型的 Kun 状态机。编译器将每条生成行关联到原始行号。生成的程序使用 `stdlib/kun/async.kun` 调度。没有就绪任务时，事件循环会等待最近的定时器，或用一次 Linux poll 同时等待多个描述符和定时器。poll 由 `seed/async21.c` 通过系统通道编号 72 提供。用户代码实际运行在 Chicken 虚拟机或生成的 ELF 中，调度不需要 Python 进程。
- 一次入口运行最多创建 256 个任务，包含入口和已完成的任务。完成后保留结果以允许重复 await，同时释放任务局部字符串和鸡对象的引用。每个任务最多有 63 个参数与本地绑定，仍受生成后 Kun 源文件大小和底层指令容量约束。
- 协程位于同一源文件内，暂不支持导出。参数、返回值及一般局部变量支持 int、uint、byte、float、bool、string、ch。简单表达式可推断类型。无法推断时请标注类型，例如 `let x: float = helper()`。数组、记录、泛型容器和复杂的匹配逻辑可以放进同步辅助函数，返回所需的基本值。
- 任务句柄使用 `let 名字 = spawn 函数(...)` 绑定，供本地 await 使用。不能当作普通整数或在任务间传递。挂起点可以出现在 if、else 和 while 内。请将 await 放在独立语句、赋值、let 初始化或 return 的开头。若希望输出等待结果，可先写 `let n = await job` 再写 `println(n)`。简单 match 分支可以调用普通函数，分支中的挂起、声明或返回请移到独立辅助逻辑。
- 协程程序中的 `__ka` 前缀由编译器保留。暂时没有取消令牌、抢占调度或多线程执行器。使用超时和明确的返回路径控制任务生命周期。

在发行包根目录运行 `sh tests/async21.sh` 可以复查轮转顺序、定时器、递归、重复 await、KFC 引用、网络超时与就绪、语法错误、四图符回放和原生执行。
