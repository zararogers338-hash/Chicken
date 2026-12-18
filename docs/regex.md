# std.regex · Unicode 正则表达式

导入 `std.regex` 后可查找、捕获、计数和替换文本。模式和输入都按 UTF-8 处理。实现通过系统运行时按需加载 PCRE2 的 8 位库，使用 UTF 和 Unicode 属性模式。输入以字节长度传递，允许内嵌 NUL。

## 读取一行观测记录

在发行包根目录运行 `./bin/kun run examples/regex.kun`，依次得到“游隼”和“游隼 若干 只”。

```text
import std.regex

fn main() {
    let record = "游隼 12 只"
    match regex.capture("^(\\p{L}+) ([0-9]+) 只$", record, 1) {
        Ok(species) => println(species)
        Err(e) => println(e)
    }
    match regex.replace_all("[0-9]+", record, "若干") {
        Ok(t) => println(t)
        Err(e) => println(e)
    }
}
```

在 Kun 字符串里，正则中的一个反斜线需要写成两个。上例中的第一组匹配 Unicode 字母，第二组匹配 ASCII 数字。`regex.capture` 的第 0 组指整个匹配。替换字符串可以引用捕获组，例如 `"[$1]"`。

## 接口

下表用 p 表示模式，s 表示待检索文本，r 表示替换字符串，i 表示捕获组编号。函数均以 regex. 调用。

| 接口 | 返回类型 | 语义 |
|---|---|---|
| `check(p)` | Result<int, string> | 编译成功返回 Ok(1)。模式错误返回含字节偏移的 Err |
| `find(p, s)` | Result<int, string> | 返回第一个匹配的零基 UTF-8 字节位置。未匹配为 Ok(-1)，模式或输入错误为 Err |
| `is_match(p, s)` | bool | 任意位置出现匹配时为 true |
| `fullmatch(p, s)` | bool | 整个文本匹配时为 true |
| `capture(p, s, i)` | Result<string, string> | 返回首个匹配中的指定捕获。未匹配、捕获缺失或组号非法时返回 Err |
| `count(p, s)` | Result<int, string> | 非重叠匹配次数，支持零宽匹配 |
| `replace(p, s, r)` | Result<string, string> | 替换首个匹配 |
| `replace_all(p, s, r)` | Result<string, string> | 替换全部非重叠匹配 |
| `error()` | string | 最近一次底层操作的错误。优先直接读取 Err 携带的消息 |

表达式 `regex.find("🐔", "鸡🐔")` 得到 Ok(3)，因为汉字“鸡”的 UTF-8 编码占 3 个字节。布尔接口遇到错误也会返回 false。要区分非法模式和未命中，请使用 check 或 find。

单个模式最长 4096 字节。模式、待检索文本与替换文本合计最多 65524 字节。替换结果最长 65536 字节。模式不允许使用按单字节吃掉 UTF-8 字符的 `\C`。匹配上下文设置了工作量、深度和堆上限。过于复杂的匹配可能返回错误。没有跨调用缓存或编译后模式句柄。

运行时需要 `libpcre2-8.so.0`。可通过 `sh tests/regex19.sh` 验证错误模式、Unicode、内嵌 NUL、零宽匹配、捕获占位符和输出上限。
