# std.json · 解析、读取与生成 JSON

0.26 支持[用路径直接读取嵌套字段](json26.md)。处理多条记录可使用[流式数据集](dataset.md)。

在文件开头写 `import std.json`。0.25 的优化原生程序可[直接构建 JSON 文档](json25.md)。结构扫描由原生运行时和坤语言参考实现共同提供，编码器仍由坤语言实现。详见 [0.24 扫描与分配](json24.md)。该模块自动引入 `std.string`。在发行包根目录可以直接执行 `./bin/kun run examples/json.kun`。

## 从嵌套数据中读取数值

[完整示例](../examples/json.kun)解析一个包含鸟名、观测数量和布尔值的对象。这里的输入是 JSON 文本。

```json
{"bird":"\u6e38\u96bc", "counts":[3,2], "seen":true}
```

`json.parse` 返回 `Result<json_doc, string>`。成功时根节点编号固定为 0。先通过 `json.get` 找到 counts 对应的数组，再用 `json.at` 读取下标 1 的元素，结果是 2。

```text
import std.json

fn main() {
    match json.parse("{\"counts\":[3,2]}") {
        Err(why) => println(why)
        Ok(doc) => {
            let counts = json.get(doc, 0, "counts")
            let id = json.at(doc, counts, 1)
            match json.int(doc, id) {
                Ok(n) => println(n)
                Err(reason) => println(reason)
            }
        }
    }
}
```

节点编号只对产生它的文档有效。文档中嵌套的子树会占用多个编号，取下一个元素时请使用容器中对应的下标。文档的内部字段由库维护，调用程序应把它当作只读数据。

## 读取接口

下表中的 d 是 `json_doc`，id 是节点编号，i 是从 0 开始的直接子项下标。

| 调用 | 返回值 | 用途 |
|---|---|---|
| `json.parse(s)` | Result<json_doc, string> | 解析一份完整文档，语法错误信息中的字节位置从 0 起算 |
| `json.valid(s)` | bool | 按 parse 的相同规则检查输入 |
| `json.kind(d, id)` | string | object、array、number、string、boolean 或 null。编号无效时为空字符串 |
| `json.get(d, id, name)` | int | 用解码后的键名查找对象成员，缺失或类型不符时返回 -1 |
| `json.at(d, id, i)` | int | 按输入顺序取对象值或数组元素，越界或类型不符时返回 -1 |
| `json.key(d, id, i)` | string | 读取对象中第 i 项的键。下标错误时返回空字符串，合法的空键也可能为空，请先检查下标 |
| `json.size(d, id)` | int | 对象成员数或数组长度，其他情况返回 -1 |
| `json.text(d, id)` | Result<string, string> | 读取字符串，解码反斜杠转义和 Unicode 代理对 |
| `json.int(d, id)` | Result<int, string> | 读取十进制整数。小数、指数形式或超出 int 范围时返回 Err |
| `json.float(d, id)` | Result<float, string> | 读取浮点数，采用 [std.string](strings.md) 的数值范围和精度限制 |
| `json.raw(d, id)` | string | 原始 JSON 片段，包含字符串引号，保留数值精度与容器内部空白。无效编号返回空字符串 |
| `json.stringify(d)` | string | 整份文档去掉字符串以外的多余空白，保留键顺序、转义和数字的原始写法 |

可以用 `json.kind(d, id) == "boolean"` 检查布尔节点，再读 `json.raw(d, id) == "true"`。如果对象中键名存在且值为 JSON 的 null，get 返回有效编号，kind 返回 `"null"`。若键名不存在，get 返回 -1。

## 生成应用响应

`json.quote(s)` 接受普通字符串，返回带双引号和转义的完整 JSON 字符串片段。空输入会生成两个双引号。输入含无效 UTF-8 或编码后超出 65536 字节时返回长度为零的字符串。

`json.array(values)` 和 `json.object(keys, values)` 都返回 `Result<string, string>`。keys 是普通键名组成的字符串数组，values 中的每一项都必须是一段完整的 JSON。库会单独校验每一项，再校验整体，防止单个值意外引入额外成员。外部提供的文本先通过 quote 转义，数值、布尔值和已有 JSON 片段则保留各自类型。

```text
import std.json

fn main() {
    let keys = array(string, 2)
    let values = array(string, 2)
    keys[0] = "bird"
    keys[1] = "counts"
    values[0] = json.quote("游隼")
    values[1] = "[3,2]"
    match json.object(keys, values) {
        Ok(body) => println(body)
        Err(why) => println(why)
    }
}
```

输出为 `{"bird":"游隼","counts":[3,2]}`。如果需要动态构造数组，可将 `json.array` 返回的 Ok 值放入 values 中。对象的键数组和值数组必须等长。

## 输入范围与错误处理

- 每份文档最多 65536 字节、4096 个值节点（根节点计入，键名不计入）、64 层对象或数组。多个文档同时驻留时也受 [KFC 堆容量](kfc.md)限制。
- 接受 UTF-8 和标准 JSON 转义，拒绝未配对代理项、原始控制字符和重复键。键名在解码后比较，`"a"` 与 `"\u0061"` 视为重复。
- 只接受一个完整值。尾随逗号、注释、单引号、BOM、前导零、NaN、Infinity 和多余内容都会被拒绝。
- 数字按语法识别，解析阶段保留源文本。即使超过数值类型的表示范围，仍可通过 raw 读取或由 stringify 原样输出。

在发行包根目录运行 `sh tests/json19.sh`。测试覆盖错误恢复、转义、嵌套访问、构造器、资源边界、KFC 回收、虚拟机、原生 ELF 和四图符回放。
