# std.table · 按列名查询、筛选和分组

需要把同一批记录反复筛选、分组或用于数值计算时，可以导入 `std.table`。它把表头和数据放进内存，保留各个单元格的原始文本，执行数值运算时才将涉及的字段转换为 Float64。只需顺序读取文件时，可以使用[流式数据集](dataset.md)。

## 把观测记录按站点求和

在发行包根目录运行 `./bin/kun run examples/table.kun`。[完整程序](../examples/table.kun)包含四次观测。

| 站点 | 鸟名 | 数量 |
|---|---|---:|
| 海滨 | 白鹭 | 2 |
| 湖心 | 游隼 | 4 |
| 海滨 | 白鹭 | 3 |
| 林地 | 喜鹊 | 1 |

程序先保留数量至少为 2 的记录，再按站点分组。海滨的两条记录相加得到 5，湖心的记录为 4。林地的记录在筛选时已排除。程序最后把分组后的数量列交给 `num.sum`。

```text
海滨 5
湖心 4
合计 9.0
```

有了自己的 CSV 文件，可以将示例中的 `table.parse_csv(observations)` 换成 `table.read_csv("birds.csv")`。程序使用的列名要与表头完全一致。

## 从文本和文件建表

```text
import std.table

fn main() {
    let h = table.parse_csv("站点,数量\n海滨,2\n湖心,4\n海滨,3")
    if h < 1 {
        println(table.error())
        exit(1)
    }
    match table.sum(h, "数量") {
        Ok(total) => println(total)
        Err(e) => println(e)
    }
    table.close(h)
}
```

- `table.parse_csv(text)` 从字符串建表，输入最多 65,536 字节。`table.read_csv(path)` 读取完整的本地常规文件，路径最后一项不能是符号链接。
- 两个接口使用与 `dataset.open_csv` 相同的 UTF-8 解析器，支持文件开头的 BOM、换行符 LF 或 CRLF、双引号包围的跨行字段及相邻两个双引号表示的引号。逗号为分隔符。
- 第一条逻辑记录是表头，不计入数据行数。列名不能重复，长度为 1 到 4,096 字节，不能含零字节。每条记录必须恰好有表头指定的列数。只有表头的文件可以生成空表。
- 成功返回正整数句柄，失败返回 -1。失败时先读取 `table.error()`，后续操作会更新错误信息。数据表在当前进程内有效，退出前用 `table.close(h)` 释放，成功返回 0。子进程请自行打开数据源。

## 按列名操作

行号和列号都从 0 开始。第一条数据的行号为 0。返回 `Result` 的函数可用 `match` 区分正常值和错误原因。

| 调用 | 结果 |
|---|---|
| `table.rows(h)`、`table.columns(h)` | 数据行数和列数，出错返回 -1 |
| `table.name(h, col)` | 第 col 列的列名，类型为 `Result<string, string>` |
| `table.cell(h, row, name)` | 去掉 CSV 引号并还原转义后的字段文本，类型为 `Result<string, string>` |
| `table.value(h, row, name)` | 单元格数值，类型为 `Result<float, string>` |
| `table.sum(h, name)`、`table.mean(h, name)` | 整列的和、算术平均数，类型为 `Result<float, string>` |
| `table.min(h, name)`、`table.max(h, name)` | 整列最小值、最大值，类型为 `Result<float, string>` |
| `table.where(h, name, text)` | 保留文本恰好等于 text 的行，返回新表 |
| `table.filter_ge(h, name, threshold)` | 保留数值大于或等于浮点阈值的行，返回新表 |
| `table.group_sum(h, key, value)`、`table.group_mean(h, key, value)` | 按 key 列分组，对 value 列求和或求平均，返回沿用这两个列名的新表。两列名称须不同 |
| `table.group_count(h, key)` | 按 key 列分组统计行数，新表第二列名为 count。如果 key 本身名为 count，第二列改用 _count |
| `table.column(h, name)` | 复制数值列为独立的 N 行 1 列 Float64 数组。需导入 `std.num` 操作此数组，最后用 `num.close` 释放 |

所有返回新表或数值数组的函数均在失败时返回 -1。创建新结果后可立即关闭原表。筛选保留原行顺序，分组按分组键首次出现的顺序排列。列名、筛选文本和分组键按字节精确比较，例如 `01` 和 `1` 分成两组。

## 数值与容量限制

- 数值字段接受有符号十进制和科学计数法。空字符串、首尾带空格的文本、十六进制、无穷大和 NaN 均会报错。数值运算遇到无法转换的字段即失败，不跳过记录。文本单元格仍可正常读取。
- 求和按输入顺序使用 Float64。累计值溢出会返回错误，平均数也要先求和。超过 2 的 53 次方的整数可能损失精度。分组数值结果以能还原 Float64 的十进制文本保存。
- 空表的列和为 0。对空列求最小值、最大值、平均数或导出数值数组都会报错。
- 每张表最多 256 列、4,194,304 条数据，单条逻辑记录最多 65,536 字节。每进程可同时持有 64 张表。表格数据、索引和分组等工作缓冲区合计预算为 256 MiB。实际可容纳的行数取决于列宽、列数和同时保留的结果。转换后的数值数组占用独立的数值库预算。
- 数据表通过系统通道 94 操作。可以运行 `sh tests/table27.sh` 验证虚拟机和优化原生程序的一致性。
