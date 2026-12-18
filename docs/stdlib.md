# Chicken 与 Kun 0.29.0-preview.13 标准库

第三预览版的等价器可通过终端命令 [kun equiv](equiv293.md) 使用。编译器优化见[循环分析](preview3.md)。

0.29 预览版提供 [B-29 原生编译](b29.md)与 [Egg 项目支持](b29-egg.md)。

0.27.1 改进[普通程序的原生性能](native271.md)，附带与 JavaScript 的对照测试（历史归档）。

0.27 新增[连续数组与矩阵](num.md)、[SIMD 与多核](kernels27.md)和[数据表](table.md)。

0.26 新增[流式数据集](dataset.md)、[嵌套字段读取](json26.md)和[单文件启动器](launch26.md)。

0.25 更新见[字典](maps25.md)、[JSON 原生路径](json25.md)和[首次编译](compile25.md)。

0.16 新增 [可恢复的 CSV 和数值转换接口](recovery.md)。构建时 csv-result.kun 和 string-result.kun 分别合入对应模块。用户继续导入 std.csv 或 std.string。

## 直接使用

在 Linux x86-64 或 WSL2 Ubuntu 下进入发行包目录，运行 `./bin/kun std` 列出可用模块。标准库接口由随包的坤语言源码提供，部分操作调用配套的原生运行库，无需单独安装、联网或手工拼接 Kun 文件。

```text
import std.math
import std.string
import std.csv

fn main() {
    let rows = csv.parse("name,value\n母鸡,9\n公鸡,16")
    let n = string.float(csv.get(rows, 1, 1))
    println(math.sqrt(n))
}
```

这段程序输出 `3.0`。将它保存为 `hello.kun` 后，可以执行以下命令。

```sh
./bin/kun check hello.kun
./bin/kun run hello.kun
./bin/kun build hello.kun ./hello
./bin/kun format hello.kun > hello.chh4
./bin/chicken run hello.chh4
```

导入语句放在所有结构体和函数声明之前。可用换行或分号分隔。重复导入只展开一次。模块的短名是最后一段，如 `import std.math` 后使用 `math.sqrt`。模块位置相对于已安装的工具链解析，应用打开文件的相对路径仍按启动程序时的目录解析。

| 导入 | 主要用途 | 参考 |
|---|---|---|
| `import std.math` | 初等数学、三角函数、sigmoid、tanh | [数学手册](math-random.md) |
| `import std.random` | 带种子的取样、洗牌、正态分布，自动载入 math | [随机数手册](math-random.md) |
| `import std.string` | UTF-8 校验、按码点切片、查找与替换、十进制转换 | [字符串手册](strings.md) |
| `import std.collections` | 整数列表、双端队列、字典和集合 | [集合手册](collections.md) |
| `import std.csv` | 读写文件、解析文本、访问表格单元格 | [CSV 手册](csv.md) |
| `import chicken.ml` | 随包扩展，提供小型 CPU 线性模型、单隐藏层网络和权重读写 | [鸡器学习示例](../examples/learn.kun) |
| `import std.os` | 进程号、参数、环境变量、目录与时钟 | [操作系统](os.md) |
| `import std.fs` | 文本、元数据、目录与文件名操作 | [文件系统](filesystem.md) |
| `import std.net` | IPv4 TCP 连接和本机监听 | [网络](net.md) |
| `import std.task` | 子进程、等待、双向消息通道 | [并发](task.md) |
| `import std.json` | 嵌套解析、读取、转义和构造 | [JSON](json.md) |
| `import std.num` | 连续 Float64 数组、矩阵乘法、线性方程求解、向量与线程控制 | [数值计算](num.md) |
| `import std.table` | 带列名的 CSV 数据表、筛选、分组和数值列导出 | [数据表](table.md) |
| `import std.dataset` | 按记录读取 JSON Lines、顶层数组和 CSV，按字段和列求和 | [数据集](dataset.md) |
| `import std.http` | 本机 HTTP 服务与 GET、POST 客户端 | [HTTP](http.md) |
| `import std.regex` | Unicode 正则匹配和捕获组替换 | [正则表达式](regex.md) |
| `import std.datetime` | 公历、时差和 Unix 毫秒 | [日期时间](datetime.md) |
| `import std.db` | SQLite 数据库、参数绑定和事务 | [数据库](db.md) |
| import std.async | 协程、事件循环和网络就绪 | [异步](async.md) |
| import std.ffi | 可信 C 共享库、签名与参数 | [FFI](ffi.md) |

0.19 中 json 自动引入 string，http 自动引入 net，datetime 自动引入 os。正则和 SQLite 的运行库依赖见[应用开发入门](applications.md)。

## 从 CSV 到鸡器学习

从发行包根目录运行 `./bin/kun run examples/learn.kun`，或直接运行 `./bin/learn`。使用相同的 [20 行合成数据](../examples/learn.csv)。示例读取表头，校验列数与非空、唯一的样本编号，然后按种子 42 打乱行号。以前 16 条记录训练线性回归，训练结束后再读取另外 4 条记录的标签。

```text
import chicken.ml
```

调用 `ml.zeros(rows, cols)` 创建行优先矩阵。用 `ml.net(1, 0, 1, 42)` 创建一个输入、无隐藏层、一个输出的模型。训练调用 `ml.fit(model, x, y, 200, 0.15)`，训练轮数和学习率固定。推理使用 `ml.predict(model, tx)`，再用 `math.sqrt(ml.mse(p, ty))` 计算测试集均方根误差。

本例保留第 4、11、14、2 号样本作为测试数据。只预测训练集均值的基线误差约为 1.1132，拟合模型的误差约为 0.0340。这个小样本实验用于检验整套接口能否协同工作，无法代表实际应用中的预测精度。

扩展保留 Kun ML 预览版的限制。矩阵不超过 65,536 个元素，模型最多 32,768 个参数。隐藏层宽度大于 0 时使用 ReLU，输出为线性分数。模型读写用 `ml.save(m, path)` 和 `ml.load(path)`，KML1 格式，保存不会覆盖同名文件。原有的 Kun-ML-preview 无需更新，也无需再用 kml 脚本来拼接本版示例。

## 字节与字符串

新内置函数 `freeze(buf, n)` 接受 bytes 缓冲区与 int 长度，复制前 n 个字节为独立 string。后续修改原缓冲区不会修改该字符串。长度须在 0 到缓冲区容量之间，否则报告 E0317。freeze 保留原始字节，包括 NUL；输入可能不是 UTF-8 时先用 `string.valid` 校验结果。内置 `len(s)` 计算字节数，库函数 `string.len(s)` 计算 Unicode 码点数。

## 在原有 HCL 中使用

`./bin/chicken std math random` 会将带 `(typed)` 的 HCL 前缀写到标准输出。可追加函数并直接编译。HCL 函数名使用下划线，例如 math_sqrt、random_new、string_len、csv_read、col_map 和 ml_net。

```sh
./bin/chicken std math > root.chh
printf '%s\n' '(fn main () (print (call math_sqrt 81.0)))' >> root.chh
./bin/chicken run root.chh
```

这个例子输出 `9.0`。如果用户程序另有结构体声明，需要放在全部函数之前。Kun 入口会自动安排结构体与函数的位置。

## 构建、兼容性与边界

- 此处的 20 个模块随发行包提供。0.15 的 [用户模块](modules.md) 与 [Egg 依赖](egg.md) 使用独立的解析及链接流程。
- 随包库按模块整体引入。库内符号最终使用前缀名，请避开 `math_`、`random_`、`string_`、`col_`、`csv_`、`ml_`、`os_`、`fs_`、`net_`、`task_`、`num_`、`table_` 等已使用的名字。程序和库仍共享函数名空间、编译器容量和 KFC 堆上限。导入许多模块会增加编译时间和产物体积。
- `stdlib/kun/` 保存可读实现。Kun 前端解析导入并选择随包提供的类型声明与函数体。构建时用 Kun 解析库源码，构建脚本只负责归类和校验生成内容。`sh build-stdlib.sh --check` 核对生成文件，修改库源码后用 `sh build-stdlib.sh --refresh` 更新 `stdlib/hcl/`。
- `format` 导出的四图符文件包含所用库的定义，部署应用时不必另带库源码。需要本版编译器支持 freeze。原先的无导入源码和 Chicken 0.13 的种子保持兼容。新版本无需替换原初之卵。
- 前端把 typed HCL 的双遍扫描缓存改为每个 64 位单元存八个字节，大小约为 5.33 MiB。这只扩展编译期输入缓存，未扩大应用的运行时堆。Kun 单个源文件的原有 128 KiB、32,768 个词法单元限制仍然有效。
- 运行 `sh tests/test.sh` 重建并验证整个发行包。只需检查标准库时，可分别运行 tests/std-numeric.sh、tests/std-string.sh、tests/std-collections.sh、tests/std-csv.sh 和 tests/std-integration.sh。
