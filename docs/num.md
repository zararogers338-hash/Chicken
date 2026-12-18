# std.num · 连续数组与矩阵

在坤语言中写 `import std.num` 即可。这个模块将向量和矩阵存储为行优先、64 字节对齐的连续 Float64 数组。向量可以表示成 1 × N 或 N × 1 的矩阵。行列下标都从 0 开始。

## 第一次相乘

```text
import std.num

fn main() {
    let a = num.arange(2, 3, 1.0, 1.0)
    if a < 1 { println(num.error()); exit(1) }
    let b = num.transpose(a)
    if b < 1 { println(num.error()); exit(1) }
    let c = num.matmul(a, b)
    if c < 1 { println(num.error()); exit(1) }

    match num.get(c, 0, 1) {
        Ok(x) => println(x)
        Err(message) => println(message)
    }
    num.close(c)
    num.close(b)
    num.close(a)
}
```

a 的两行分别是 1、2、3 和 4、5、6。乘以转置后得到一个 2 × 2 的矩阵。第 0 行第 1 列的值是两行的点积，即 1 × 4 + 2 × 5 + 3 × 6 = 32。程序打印 32.0。

## 生命周期和错误

- 新数组以正整数句柄表示，创建失败返回 -1。立即读取 `num.error()` 获取原因。操作单个数值的 get、dot、sum、mean、min 和 max 返回 `Result<float, string>`，在 Err 分支读取原因。对表格执行 column 失败时请读 `table.error()`。
- 数组由本进程的数值运行库保管。把句柄赋给另一个变量时，两个变量指向同一块数据。使用 `num.copy(a)` 获得独立副本。除 set 外，矩阵运算保留输入。使用完每个独立句柄后调用一次 `num.close(h)`，成功返回 0。已关闭的句柄失效，程序结束后操作系统收回剩余内存。KFC 不会跟踪这些整数句柄。
- 一个进程最多同时持有 256 个数组。所有数组数据合计最多 512 MiB，相当于 67,108,864 个 Float64 元素，包括未关闭的旧数组和求解时的辅助矩阵。这个预算不包含线程栈、KFC 和数据表。给新结果预留内存。数组行列须为正数。
- 句柄由创建它的进程使用，不能跨 `task.fork()` 传给子进程。子进程须创建自己的数组。数据表句柄和数值数组句柄不可互换。
- 输入限有限浮点值。批量运算遇到除零、无效算术或浮点溢出会报告错误并丢弃本次结果。浮点数有舍入误差。若必须精确表示大于 2⁵³ 的整数，避免转成 Float64。

### 跨库句柄和位模式

Preview 4 为数据库连接、预处理语句、FFI 库、FFI 绑定、矩阵和数据表分配了互不重叠的编号范围。数据流读取器保留原有的 16 位编号范围。运行时会检查种类、当前进程和存活编号。误将数据库连接传给 `num.close` 会返回 -1，矩阵和连接都保持可用。编号在一个进程的资源池内单调递增，释放后重用槽位会分配新编号，耗尽时报错。接口参数仍是 int，编译时无法替调用者确认种类。请勿依赖具体编号，跨进程传递或持久化句柄。

`num.from_floats`、`num.copy_to`、`num.get` 和 `num.set` 通过[浮点位模式](types.md)传输每个有限数。正零和负零的符号、最小次正规数、最大有限值在复制过程中都得到保留。实际运算仍遵从浮点运算规则。[回归测试](../tests/interop294.sh)同时检查跨库误用和 2,048 项分包边界。

## 建立、访问与搬运数据

下表中的 r、c 是行数与列数，i、j 是下标。句柄、维度、下标都用 int。x、step 和 offset 用 float。

| 调用 | 结果 |
|---|---|
| `num.zeros(r, c)`、`num.ones(r, c)`、`num.full(r, c, x)` | 全零、全一或填充指定值的新数组 |
| `num.eye(n)` | n × n 的单位矩阵 |
| `num.arange(r, c, x, step)` | 按行填入 x + t × step，t 从 0 开始 |
| `num.from_floats(data, r, c)` | 复制已有的 Kun floats，长度须等于 r × c |
| `num.copy_to(h, data)` | 复制回等长的 Kun floats，成功返回 0，失败返回 -1 |
| `num.rows(h)`、`num.cols(h)`、`num.size(h)` | 行数、列数、元素总数。无效句柄返回 -1 |
| `num.get(h, i, j)`、`num.set(h, i, j, x)` | 读取一个值，或原地写入一个值。set 成功返回 0，失败返回 -1 |
| `num.copy(h)`、`num.reshape(h, r, c)` | 独立副本。reshape 保留元素总数和顺序 |
| `num.memory()` | 当前数组数据占用的字节数 |

由 [std.table](table.md) 导出列时使用 `table.column(t, "数量")`。由旧版鸡器学习的 ml_matrix 转换时使用 `num.from_floats(a.data, a.rows, a.cols)`。两次计算之间让数据留在数值库中，能省去多次格式转换。参见迁移耗时测量（历史归档）。

## 计算

| 调用 | 数学意义与形状要求 |
|---|---|
| `num.add(a,b)`、`num.sub(a,b)`、`num.mul(a,b)`、`num.div(a,b)` | 同形数组逐项加、减、乘、除。目前没有隐式广播 |
| `num.scale(a,x)`、`num.affine(a,x,offset)` | 每个元素乘 x，或乘 x 后加 offset |
| `num.sum(a)`、`num.mean(a)`、`num.min(a)`、`num.max(a)` | 全部元素的和、算术平均数、最小值和最大值 |
| `num.dot(a,b)` | 同形数组对应元素乘积的总和，返回一个标量 |
| `num.transpose(a)` | 交换行与列 |
| `num.hstack(a,b)` | 沿列拼接，行数须相同 |
| `num.matmul(a,b)` | m × k 乘 k × n 得到 m × n 的矩阵 |
| `num.solve(a,b)` | 解 aX = b。a 是方阵，b 可有多列，行数与 a 相同 |

solve 使用带部分选主元的高斯消元，零主元时报错。求解器不估计条件数，病态矩阵即使成功返回也可能误差较大。使用 [fit27.kun](../examples/fit27.kun) 可以验证小型线性拟合示例。该例的输入已居中，只有一个特征和截距项。

## 控制 SIMD 和多核

```text
let width = num.simd(true)
let limit = num.threads(4)
let total = num.dot(a, b)
let used = num.workers()
```

- 默认允许 SIMD，使用一个线程。可调用 `num.simd(false)` 做标量对照。simd 和 `num.lanes()` 返回当前可用的 Float64 通道数，标量为 1，AVX2 为 4。
- `num.cores()` 返回当前进程允许的逻辑处理器数，封顶 32。`num.threads(n)` 接受 1 到 32，返回生效的并发上限，无效输入返回 -1。调用线程计入总数。
- `num.workers()` 返回最近一次计算实际参与的线程数。短输入可能仅用一个线程。对同一批数据，线程协调开销有时大于并行收益。通过 `num.threads(1)` 切回单线程。
- 读取器、表格分组、普通用户循环和求解器仍串行执行。支持向量化与多核的批量操作、硬件检测及调度策略见[内核说明](kernels27.md)。

从发行包根目录运行 `./bin/kun run examples/parallel27.kun` 查看当前机器上的通道数和实际线程数。运行 `sh tests/num27.sh` 可检查数字边界、矩阵形状、求解、线程池、进程隔离和多种后端。
