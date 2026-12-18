# std.json · 0.26 嵌套读取与字段投影

从一份 JSON 中只读取一个字段时，可以直接调用 `json.select_int`、`json.select_text` 或 `json.select_raw`。这三个函数会完整验证文档，在本次调用内建立临时索引，按 JSON Pointer 选择一个值。它们不会在坤语言的托管堆中建立完整的 json_doc。

如果要反复读取同一份文档的多个字段，先用 [json.parse](json.md) 解析一次，再调用 get、at 等方法。多个 select 调用会各自重新扫描，不能共享索引。

## 读取数组里的字段

```text
import std.json

fn main() {
    let text = "{\"rows\":[{\"鸟/名\":\"游隼\",\"count\":3},{\"鸟/名\":\"白鹭\",\"count\":5}]}"
    match json.select_text(text, "/rows/0/鸟~1名") {
        Ok(name) => println(name)
        Err(e) => println(e)
    }
    match json.select_int(text, "/rows/1/count") {
        Ok(n) => println(n)
        Err(e) => println(e)
    }
    match json.select_raw(text, "/rows/1") {
        Ok(row) => println(row)
        Err(e) => println(e)
    }
}
```

预期输出如下。

```text
游隼
5
{"鸟/名":"白鹭","count":5}
```

| 接口 | 结果类型 | 选中内容 |
|---|---|---|
| `json.select_int(source, path)` | Result<int, string> | 有符号 64 位十进制整数。小数、指数形式、字符串数字和超出范围的数返回 Err |
| `json.select_text(source, path)` | Result<string, string> | 已解码的 JSON 字符串，去掉引号并还原转义，保留内嵌零字节 |
| `json.select_raw(source, path)` | Result<string, string> | 原始值对应的源码片段。字符串保留引号和转义，对象、数组保留内部空白 |

## 路径怎么写

- 空字符串 `""` 选择根节点。单个 `"/"` 选择对象中名字为空的键。
- 从根开始，每次用一个斜线向下取一层。数组下标从 0 开始，写成十进制。`/rows/1/count` 取第二行的 count。数组下标不允许多余前导零。对象的键则按字面值比较，例如 `/01` 仍然可以选中名为 01 的对象成员。
- 键里的 `/` 写作 `~1`，键里的 `~` 写作 `~0`。路径使用 UTF-8 文本，不能随意写其他波浪号转义。支持中文和空格，不处理 URL 百分号编码或通配符。
- 选择字段并不会跳过其余部分的语法检查。例如 `{"count":3,"x":0,"x":1}` 含重复键，读取 /count 也会得到 Err。缺少字段、类型错误、路径非法及文档解析失败可按错误文本区分。

## 容量与执行方式

select 的 source 和 path 共用系统通道的一个数据包，两者合计最长 65528 字节。完整 json.parse 仍按单份 65536 字节、4096 个节点、64 层容器的上限处理。处理多份记录的大文件时应按记录流式读取，不能把任意大文件作为单个 source 传入。std.dataset 在读取一条 JSON 记录后保留该条的索引，可按不同路径查询同一行；读取下一条或关闭读取器后释放之前的索引。只做整列求和时可使用其批量接口。

单编译单元的 Kun 代码经 `kun build -O` 构建为 CHN3 后，在 [0.25 的直接文档构建](json25.md)基础上，编译器可识别 json.at、size、kind、key、text 和 select_int。数组或对象遍历依照前序索引中的 next 跳过嵌套子树。短记录的 select_int 在原文和路径合计不超过 4096 字节时可直接构造整数结果。额外保护包括堆对象布局、节点编号、字段类型、跳转范围和垃圾回收阈值。不能安全执行的请求继续走普通库路径。

当 KFC 中仅有一段空闲空间时，分配器批量处理该段上连续的分配，在当前调用结束时提交剩余空间的分箱信息。逻辑分配顺序、存活对象和回收时机保持与普通路径一致。原生函数不会保存上次解析的文档或查询结果。可在编译前把 KUN_JSON_BACKEND 设为 reference，关闭这些直接调用进行比较。统计项 json_sites 只表示已生成的调用位置数。

在发行包根目录运行 `sh tests/json26.sh`，可验证 JSON Pointer 的特殊键、Unicode、整数边界、嵌套读取、非法索引的回退行为，以及两种构建路径的七项 KFC 指标。
