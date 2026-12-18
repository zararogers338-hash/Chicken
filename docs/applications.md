# 鸡语言 0.29.0-preview.13 应用开发

0.29 预览版提供 [B-29 原生编译](b29.md)与 [Egg 项目支持](b29-egg.md)。

0.27.1 改进[普通程序的原生性能](native271.md)，附带与 JavaScript 的对照测试（历史归档）。

0.27 新增[连续数组与矩阵](num.md)、[SIMD 与多核](kernels27.md)和[数据表](table.md)。

0.26 新增[流式数据集](dataset.md)、[嵌套字段读取](json26.md)和[单文件启动器](launch26.md)。

0.25 更新见[字典](maps25.md)、[JSON 原生路径](json25.md)和[首次编译](compile25.md)。

0.24 新增[寄存器后端](native24.md)和[编译缓存](cache.md)。此前更新见[对象与抽象](abstractions.md)、[协程与事件循环](async.md)、[中间表示与优化](optimizer.md)、[C 外部函数接口](ffi.md)。扩展语法的编译步骤需要 Python 3.10 以上版本。

## 运行一套能保存数据的观测服务

在 Linux x86-64 或 WSL2 Ubuntu 终端进入发行包目录。可先运行预编译程序，再从源码运行同一个示例。

```sh
./bin/observations
./bin/kun run examples/observations.kun
```

两种方式都会在本机临时端口上启动一个短时服务，父进程通过 HTTP 提交三次观测、查询一次汇总，随后等待子进程退出。默认使用内存数据库，不会在工作目录中创建数据文件。

```text
HTTP 201 {"saved":true}
HTTP 422 {"error":"invalid count"}
HTTP 201 {"saved":true}
HTTP 200 [{"species":"信天翁","count":5,"latest":"2024-02-29T01:30:00.000Z"}]
```

第一次提交 3 只，第二次提交负数，第三次提交 2 只。两条有效记录的观测时间分别为东八区 08:00 和 UTC 01:30。换算为 UTC 后分别为 00:00 和 01:30，因而汇总显示较晚的 01:30。

[完整源码](../examples/observations.kun)包含服务端、客户端和数据处理逻辑。几个值得单步查看的函数如下。

| 函数 | 负责的工作 |
|---|---|
| `handle` | 读取 HTTP 请求，检查路径、方法与媒体类型，解析 JSON |
| `record` | 提取字段，用 Unicode 正则校验鸟种，检查数量及日期 |
| `insert_row` | 预编译 INSERT，分别绑定鸟种、数量和时间戳 |
| `list_rows`、`summary` | SQL 分组求和，把最新时间转换成 UTC，编码为 JSON 数组 |

## 在另一个终端访问服务

在第一个终端执行以下命令。SQLite 会在指定路径创建或打开数据库，程序启动后会打印实际使用的地址。默认仅监听 127.0.0.1，等待下一条连接超过约 30 秒时自动退出。随时可用 Ctrl+C 停止，再指定同一路径重新启动。

```sh
./bin/observations serve ./birds.sqlite3
```

在第二个终端中，先执行第一行，把第一个终端打印的完整地址粘贴进去并按回车，然后执行两条 curl 命令。

```sh
read -r URL
curl -i -H 'Content-Type: application/json' \
  --data-binary '{"species":"游隼","count":3,"at":"2024-03-01T00:30:00.125+08:00"}' "$URL"
curl -i "$URL"
```

对于一个空数据库，第二次请求的正文应为以下内容。

```json
[{"species":"游隼","count":3,"latest":"2024-02-29T16:30:00.125Z"}]
```

每个成功的 POST 会增加一条记录。重复提交同一请求会重复计数。GET 按鸟种名排序，最多显示前 20 个鸟种的汇总。示例没有身份验证，适合在本机练习。

| 请求 | 结果 |
|---|---|
| `POST /observations` | 需要 application/json。species 为 1 至 40 个字符，首尾为 Unicode 字母，中间还可用空格、英文单引号和连字符。count 为 0 至 1000000 的整数。at 为日期或明确时区的时间戳。成功返回 201 |
| `GET /observations` | 返回含 species、count、latest 的数组，无数据时为 [] |
| 请求或 JSON 格式错误 | 400 |
| 路径、方法、媒体类型错误 | 分别为 404、405、415 |
| 字段值或类型错误 | 422，记录不会写入 |
| 数据库执行失败 | 500 |

在 VS Code 中可选择“Kun · 本地观测 API”启动单进程调试。默认工作区配置使用内存数据库。要保留数据，将配置中的第二个参数改成数据库文件名。无参数的双进程演示请用运行按钮或终端启动。

## 五个模块各自能做什么

| 模块 | 主要功能 | 单项示例 |
|---|---|---|
| [std.json](json.md) | 嵌套对象与数组、字段读取、转义、构造和序列化 | [json.kun](../examples/json.kun) |
| [std.http](http.md) | HTTP 请求与响应、GET、POST、分块传输 | [http-loopback.kun](../examples/http-loopback.kun) |
| [std.regex](regex.md) | Unicode 正则、捕获组、搜索、计数与替换 | [regex.kun](../examples/regex.kun) |
| [std.datetime](datetime.md) | Unix 毫秒、日期校验、固定时差、UTC 与星期 | [datetime.kun](../examples/datetime.kun) |
| [std.db](db.md) | SQLite 文件与内存数据库、绑定参数、事务和结果集 | [db-birds.kun](../examples/db-birds.kun) |

## 环境、兼容与复建

- 目标是 Linux x86-64，已实测 WSL2 Ubuntu 24.04。Windows 本地 VS Code 使用 B-29 预览扩展（历史归档），通过 WSL2 调用编译工具。
- 随包的 0.19 系统运行时和以它生成的应用需要 glibc 2.34 或更高版本。PCRE2 与 SQLite 只在使用时加载。Ubuntu 对应运行库包名为 `libpcre2-8-0` 和 `libsqlite3-0`。普通编译和执行不需要本机 C 编译器。扩展的语言服务和调试适配器仍需要 Python 3.10 或更高版本。
- 0.18 的原初之卵和编译器种子保持原样。系统扩展包含两个新增 C 接口，详见 [语言规格](language.md)。使用新库的程序请使用 0.19 工具链重新编译。若项目导入别名占用了 json、http、regex、datetime 或 db，请选用其他别名。
- HTTP 使用明文 IPv4 TCP，客户端连接 localhost 或数字 IPv4，服务端仅监听本机。暂不提供 TLS、域名解析、长连接或 HTTP/2。时间接口支持固定偏移，不包含城市时区和夏令时数据库。数据库驱动仅提供 SQLite。
- `sh build-system.sh --check` 用本机 GNU 汇编器、C 编译器、链接器和开发头文件重建两个运行时并逐字节比较。参考构建使用 Ubuntu 24.04、GCC 13.3、binutils 2.42，以及 libpcre2-dev 和 libsqlite3-dev。其他工具链的输出可能不同。使用已编译的应用无需这些开发包。
- `./tests/test.sh` 执行完整回归。单独运行 `python3 -I -B tests/observations19.py` 可复查本地 API，包括独立 HTTP 客户端、异常输入、服务重启和 SQLite 文件完整性。该测试只写入临时目录。
