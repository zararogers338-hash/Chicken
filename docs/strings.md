# std.string 字符串处理

需要在收到非法数字时继续执行，请使用 0.16 新增的 `string.try_int` 和 `string.try_float`，返回 Result。参见[错误处理示例](recovery.md)。

在 Kun 文件开头写 `import std.string`。下面的程序从一行文本中取出名称和数值。

```text
import std.string

fn main() {
    let row = "  蓝鹊🐤 | -1.25e2 "
    let fields = string.split(row, "|")
    let label = string.trim(fields[0])
    println(string.len(label))
    println(string.slice(label, 0, 2))
    println(string.float(string.trim(fields[1])))
}
```

程序依次输出 `3`、`蓝鹊` 和 `-125.0`。内置 `len(label)` 计算的是 UTF-8 字节数，这个例子中为 10。

## 索引和切片

`string.len`、`string.find` 和 `string.slice` 使用从 0 开始的 Unicode 标量索引。组合附加符号、变体选择符和表情序列中的每个标量都单独计数。搜索按原文精确匹配，区分大小写，不进行 Unicode 规范化。字符串可以包含零字节。

| 调用 | 结果 |
|---|---|
| `string.valid(s)` | 返回 `bool`，可用来检查通过 `freeze` 生成的字符串是否包含合法 UTF-8。 |
| `string.len(s)` | 返回标量数量，类型为 `int`。 |
| `string.slice(s, start, end)` | 返回左闭右开的区间 `[start, end)`，要求 `0 <= start <= end <= string.len(s)`。 |
| `string.find(s, needle)` | 返回首次出现的位置，找不到时返回 `-1`，查找空串返回 `0`。 |
| `string.contains(s, needle)` | 返回是否找到子串。空串也算找到。 |

## 分隔与拼接

| 调用 | 结果 |
|---|---|
| `string.split(s, sep)` | 返回字符串数组 `strs`。按完整分隔串从左向右切分，保留首尾及连续分隔符产生的空字段。空输入得到一个空字段。 |
| `string.join(parts, sep)` | 用 `sep` 连接 `strs` 中的各项。空数组得到空字符串。 |
| `string.concat(a, b)` | 返回两段字符串的拼接结果。 |
| `string.replace(s, old, replacement)` | 从左向右替换全部互不重叠的匹配。替换结果不会再次参与匹配。 |
| `string.trim(s)` | 去掉两端的 ASCII 空白，包括空格和字节 9 至 13。保留全角空格。 |

例如，`string.split("::甲::::乙::", "::")` 产生五个字段。用 `"/"` 连接后得到 `"/甲//乙/"`。带引号、转义或跨行字段的 CSV 需要专门的 CSV 解析器。

## 十进制转换

| 调用 | 输入与范围 |
|---|---|
| `string.int(value)` | 可选正负号和至少一位 ASCII 数字。支持完整的有符号 64 位整数范围。 |
| `string.from_int(n)` | 把有符号整数写成十进制字符串。仅负数带负号。 |
| `string.float(value)` | 支持可选正负号、小数点以及 `e` 或 `E` 引导的十进制指数，例如 `-.5`、`12.` 和 `+1.25e-3`。尾数中至少要有一位数字。 |

浮点解析去掉小数点并忽略前导零后，最多接受 18 位数字，尾随零也占位。显式指数减去小数位数得到的十进制幂必须在 −288 至 288 之间。结果采用 binary64，整数转浮点及十进制缩放可能产生舍入误差。数值转换不会自动去掉空白，需要时先调用 `string.trim`。

## 错误和资源

非法 UTF-8、越界切片、空的切分分隔串或被替换串、格式错误或超出上述范围的数字会向标准错误输出一条以 `std.string` 开头的消息，程序以 65 退出。`string.valid` 在 UTF-8 无效时只返回 `false`。

搜索使用 KMP 算法，辅助表长度为模式串的字节数。切分、拼接和替换会分配数组及字符串，受 Chicken 运行时堆容量限制。可在工具链根目录执行 `sh tests/std-string.sh` 验证示例所用功能及错误处理。
