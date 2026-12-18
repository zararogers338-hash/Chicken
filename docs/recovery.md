# 用 Result 处理 CSV 和数字转换错误

Kun 0.16 的四个 `try_` 函数把可预期的输入错误交给调用者处理。成功时返回 `Ok(值)`，失败时返回 `Err(原因)`。原因是一个简短的英文字符串。函数本身不打印这类错误，程序可以在 `match` 的两个分支中决定下一步。

| 导入 | 调用 | 返回类型 |
|---|---|---|
| `import std.csv` | `csv.try_read(path)` | `Result<csv_table,string>` |
| `import std.csv` | `csv.try_parse(text)` | `Result<csv_table,string>` |
| `import std.string` | `string.try_int(text)` | `Result<int,string>` |
| `import std.string` | `string.try_float(text)` | `Result<float,string>` |

原有的 `csv.read`、`csv.parse`、`string.int` 和 `string.float` 保持原来的行为。遇到输入错误时，它们向标准错误输出诊断并退出。数字和 CSV 格式错误返回 65，CSV 文件打不开返回 66，读文件或关闭文件失败返回 74。原有 CSV 格式诊断还会标出逻辑记录号和字段号。

## 跳过无效数量，继续统计

将下面的代码保存为 `recover.kun`，在发行包根目录执行 `./bin/kun run recover.kun`。

```text
import std.csv
import std.string

fn main() {
    let parsed = csv.try_parse("鸟名,数量\n信天翁,3\n绿头鸭,?\n游隼,5")
    match parsed {
        Err(reason) => { println(reason) }
        Ok(t) => {
            if t.cols != 2 { println("需要两列"); return }
            let total = 0
            let row = 1
            while row < t.rows {
                let count = string.try_int(csv.get(t, row, 1))
                match count {
                    Ok(n) => { total = total + n }
                    Err(e) => { print(csv.get(t, row, 0)); print(" "); println(e) }
                }
                row = row + 1
            }
            println(total)
        }
    }
}
```

程序输出如下。

```text
绿头鸭 invalid integer
8
```

表头占第 0 行。外层 `match` 确认已读到完整表格，随后检查列数。内层 `match` 逐行转换数量。遇到 `?` 时，程序打印鸟名和原因，继续读取下一行，因此仍能把 3 和 5 相加。

要读取文件，可以把 `let parsed = ...` 那一行换成 `let parsed = csv.try_read("survey.csv")`。相对路径从程序运行目录计算。文件找不到时，外层 `Err` 分支会打印 `cannot open file`。如果表头有两列而下一行只有一列，外层分支会打印 `too few fields`。这两种情况下都不会返回部分表格。

## 支持的输入和限制

- **CSV** 接受 UTF-8，允许文件开头有一个 BOM，行尾可用 LF 或 CRLF。引用内可包含逗号、换行和成对转义的双引号。空输入返回 0 行 0 列的表。每行列数须一致。最多 16,384 个单元格，每格最多 65,536 字节，解码后所有字段合计最多 131,072 字节。文件读取和文本解析共用相同规则。
- **整数** 接受可选的 `+` 或 `-` 和至少一位 ASCII 数字，允许前导零。范围为 −9223372036854775808 至 9223372036854775807，包含两端。
- **浮点数** 支持可选符号、小数点和 `e` 或 `E` 指数，例如 `+.5E+2`、`12.` 和 `-12.50e-1`。尾数至少有一位数字。去掉小数点和前导零后最多 18 位，尾随零计入。显式指数默认为 0，减去小数位数后的结果必须在 −288 至 288 之间。例如 `1e-288` 合法，`1.0e-288` 超出范围。成功时采用与 `string.float` 相同的 binary64 舍入。
- **空白** 不会被自动去除。处理来自 CSV 的带空格数字时，可先调用 `string.trim` 去除两端的 ASCII 空白。

常见错误原因见下表。

| 情况 | `Err` 中的字符串示例 |
|---|---|
| 文件无法打开、读取失败或关闭失败 | `cannot open file`、`read failed`、`close failed` |
| CSV 编码、引号或列数错误 | `invalid UTF-8`、`unterminated quoted field`、`too many fields` |
| CSV 超过容量限制 | `byte limit exceeded`、`field count limit exceeded` |
| 整数格式错误或越界 | `invalid integer`、`integer out of range` |
| 浮点数格式错误或越界 | `missing exponent digits`、`decimal too long`、`decimal exponent out of range` |

## 哪些错误仍会终止程序

`csv.try_read` 会在返回前关闭已打开的文件，即使发现格式错误。它和 `csv.try_parse` 只负责读取和解析。后续的 `csv.get` 仍要求下标在有效范围内，`csv.write` 仍要求目标文件尚未存在。对表格做索引前请先检查 `rows` 和 `cols`。

`Result` 也不会接管运行时故障。例如，两个合法的整数相加仍可能溢出。即使输入符合 CSV 容量限制，程序中其他存活对象也可能占满 [KFC 堆](kfc.md)。这类故障仍按原有运行时规则处理。

更多示例见 [CSV 手册](csv.md) 和 [字符串手册](strings.md)。可在发行包根目录执行 `sh tests/std-csv-result.sh` 和 `sh tests/std-string-result.sh`，检查出错后能否继续处理有效输入。
