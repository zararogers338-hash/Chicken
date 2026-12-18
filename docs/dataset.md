# std.dataset · 按记录处理大文件

需要按列名筛选、分组或转成数值向量时，参见 [std.table](table.md)。只消费一次的长文件可使用 std.dataset 流式读取。

在文件开头写 `import std.dataset`。当整份文件超过单个 Kun 字符串或 JSON 文档的容量时，可以让读取器逐条处理。已有的 `std.csv`、`json.parse` 仍适合需要随机访问的短表或单个文档。

## 先数一下鸟

发行包自带的[三条观测](../examples/sightings.jsonl)中，每条记录都有一个 observation 对象。下面的[示例程序](../examples/stream.kun)对这个对象的 count 字段求和。

```sh
./bin/kun run examples/stream.kun
./bin/kun run examples/stream.kun -- examples/sightings.jsonl /observation/count
```

两次都输出「记录数 3」和「观测总数 10」。若只需要求和，打开文件后调用一次 `dataset.sum_int(h, "/observation/count")` 即可。需要过滤、比较或读取多列时，参考逐条遍历示例（历史归档）。这个基准文件的 count 在顶层，所以使用 `/count`。

## 打开与遍历

| 接口 | 读取方式 |
|---|---|
| `dataset.open(path)` | JSON Lines，每行一个完整 JSON 值。支持 LF、CRLF 和没有末尾换行的最后一条。空行会报错 |
| `dataset.open_array(path)` | 一份顶层数组，每个元素是一条记录。元素可以是对象、数组或标量，支持跨行排版 |
| `dataset.open_csv(path)` | UTF-8 逗号分隔文本，支持文件开头的 BOM、LF、CRLF、双引号包围的跨行字段和连续两个双引号表示的引号 |

打开本地常规文件会返回正整数句柄，路径的最后一项不能是符号链接。失败返回负数，请在其他操作前读取 `dataset.error()`。相对路径以程序工作目录为准。

1. 调用 `dataset.next(h)`。返回 1 时可查询当前记录，0 表示已到文件末尾，负数表示读取或解析失败。需要检查到文件末尾，才能确认后续记录以及顶层数组结尾也有效。
2. 用下表的查询函数读取当前记录。查询返回 `Result`，用 `match` 区分成功与错误。查询缺少的字段不会跳到下一行，可在同一行读取别的字段。
3. 调用 `dataset.count(h)` 得到已成功消费的记录数，包含自行跳过的 CSV 表头。正常结束或中途出错均需调用 `dataset.close(h)`。关闭或继续读取后，先前返回的字符串仍可使用。

| 接口 | 成功时得到 |
|---|---|
| `dataset.int(h, path)` | JSON 中的有符号 64 位十进制整数 |
| `dataset.text(h, path)` | 已还原转义的 JSON 字符串 |
| `dataset.raw(h, path)` | 值对应的 JSON 源码，包括字符串引号 |
| `dataset.columns(h)` | 当前 CSV 记录的列数，直接返回 int，出错为负数 |
| `dataset.cell(h, col)` | CSV 第 col 列的字符串，列号从 0 开始 |

JSON 路径使用 [JSON Pointer](json26.md)。例如 `/rows/1/count` 读取第二个元素中的 count，空路径选择根节点。同一记录内可复用索引。

## 批量求和与错误处理

`dataset.sum_int(h, path)` 对 JSON 字段求和，`dataset.sum_column(h, col)` 对 CSV 整数列求和。两者从**下一条未读记录**一直读到末尾，返回 `Result<int, string>`。CSV 表头视为普通记录，有表头时先调用一次 next 并检查其返回值。没有剩余记录时总数为 0。

每条 JSON 都要通过完整校验。数值不接受小数、指数形式或带引号的 JSON 字符串。CSV 整数允许负号，其余须为十进制数字。缺列、字段类型错误、数据损坏或中间和超出有符号 64 位范围时，批量读取返回含记录位置的错误，丢弃部分和。读取器遇到坏记录后请关闭并在修复输入后重新打开。

## 容量

- 文件总长可超过 64 KiB。单条 JSON Lines、数组元素或 CSV 逻辑记录最多 65,536 字节。一个跨行 CSV 字段只计入一条逻辑记录。
- 每个 JSON 值最多 4,096 个节点、64 层容器。CSV 每行最多 4,096 列。单个庞大对象需拆成记录后处理。
- 同一进程最多同时打开 16 个读取器，累计最多打开 65,535 次。关闭后不复用旧句柄。子进程请自行打开文件。
- 程序若自行保存所有查询结果，内存仍会随记录数增长。仅逐行消费或求和时读取器只保留有界缓冲区和当前记录。

可运行 `sh tests/dataset26.sh` 复查边界和错误处理，或查看大文件对照测量（历史归档）。
