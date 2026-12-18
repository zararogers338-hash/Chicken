# 坤语言 0.16 的泛型列表与映射

`List<T>` 保存有序的同类型元素，适合按位置读写和在末尾增删。`Map<string, T>` 用字符串查找值，适合计数和按名称索引。两种容器都可直接使用，无需导入模块。

## 统计词频

将下面的代码保存为 `words.kun`，在发行包根目录运行 `./bin/kun run words.kun`。

```text
fn tally(words: List<string>, counts: Map<string, int>) {
    let i = 0
    while i < words.len() {
        let key = words.get(i)
        counts.put(key, counts.get(key, 0) + 1)
        i = i + 1
    }
}

fn main() {
    let words = List<string>()
    words.push("公鸡")
    words.push("小鸡")
    words.push("公鸡")
    let counts: Map<string, int> = Map<string, int>()
    tally(words, counts)
    println(counts.len())
    match counts.try_get("公鸡") {
        Some(n) => { println(n) }
        None => { println("尚未记录") }
    }
    println(counts.remove("母鸡"))
}
```

输出依次为 `2`、`2` 和 `false`。列表里有两个不同的词，“公鸡”出现两次，最后一次删除的“母鸡”没有记录。计数函数用 `get(key, 0)` 把未出现过的词按零次处理。

## 创建、传参和共享修改

`T` 支持 `int`、`uint`、`float`、`bool`、`byte`、`string` 和 `ch`。列表元素和映射的值必须符合各自的类型。映射的键固定为 `string`。空容器用 `List<T>()` 和 `Map<string, T>()` 构造，括号内不传参数。

方法调用的点号前要写**变量名或带类型的函数参数名**。直接构造时可以让编译器推断类型，如 `let xs = List<int>()`。若容器来自函数返回值或结构体字段，请先用明确的容器类型绑定到局部变量，再调用方法。把 `readings().pop()` 拆成 `let xs: List<int> = readings()` 和 `xs.pop()` 即可。

赋值和传参共享容器。下面的 `view` 与 `xs` 都指向同一个列表。

```text
fn readings() -> List<int> {
    let values = List<int>()
    values.push(8)
    return values
}

fn main() {
    let xs: List<int> = readings()
    let view = xs
    view.set(0, 13)
    println(xs.pop())
    match view.try_get(0) {
        Some(v) => { println(v) }
        None => { println("列表已空") }
    }
}
```

这段程序输出 `13` 和“列表已空”。`view.set` 改写了原来的 8，`xs.pop` 随后取走了唯一的元素。

## 列表方法

列表下标从 0 开始，类型为 `int`。下标 `i` 有效的条件是 `0 <= i && i < xs.len()`。

| 调用 | 返回值 | 作用 |
|---|---|---|
| `xs.len()` | `int` | 当前元素个数 |
| `xs.push(v)` | 无 | 将一个 `T` 加到末尾，空间不足时自动扩容 |
| `xs.get(i)` | `T` | 读取指定位置，越界时终止程序 |
| `xs.try_get(i)` | `Option<T>` | 位置有效时返回 `Some(v)`，越界时返回 `None` |
| `xs.set(i, v)` | 无 | 替换已有位置的值。要在末尾新增元素，请用 `push` |
| `xs.pop()` | `T` | 移除并返回末尾元素，空列表上调用会终止程序 |

`get`、`set`、`pop` 都按逻辑长度检查边界，即使底层仍有空位也不能越界。失败时标准错误输出 `List index out of range`，进程以状态码 70 结束。下标来自外部输入时，优先用 `try_get` 读取。调用 `pop` 前可先检查 `xs.len() > 0`。

## 映射方法

| 调用 | 返回值 | 作用 |
|---|---|---|
| `m.len()` | `int` | 当前不同键的数量 |
| `m.put(key, v)` | 无 | 新增或覆盖。覆盖已有值时长度不变 |
| `m.has(key)` | `bool` | 检查键是否存在 |
| `m.get(key, fallback)` | `T` | 存在时返回对应值，缺失时返回同类型的默认值，不会插入记录 |
| `m.try_get(key)` | `Option<T>` | 存在时返回 `Some(v)`，缺失时返回 `None` |
| `m.remove(key)` | `bool` | 实际删除了记录才返回 `true` |

字符串按字节内容匹配，允许空字符串、中文和内嵌的 `\0`。即使记录的值恰好为 0、`false` 或空字符串，`has` 仍会返回 `true`。如果要区分“缺失”和“存在但值为空”，可用 `try_get` 配合 `match`。映射的 `get` 会像普通函数一样先求出默认值参数，若只希望在缺失时执行一段计算，请把它放到 `None` 分支中。

## 当前限制与常见诊断

- 当前不支持用自定义结构体、其他容器或 `Option` 直接充当 `T`，也不支持 `xs[i]` 或 `m[key]` 访问。使用上表中的方法。若需要整数队列、排序、集合或键列表，可参阅[集合标准库](collections.md)。
- 编译器为用到的具体类型生成专用代码，并为查询结果登记对应的 `Option<T>`。同一编译单元可复用相同的类型，仍受后端代码大小、内存和泛型实例总数限制。不要给自己的标识符使用保留前缀 `__g`。
- 列表按需将容量翻倍。映射通过开放寻址处理哈希冲突，必要时重建索引。移除的数据槽会被清空，保留在其他位置的引用仍有效。移除不会立即缩小底层数组。字符串和鸡对象的回收规则参见 [KFC](kfc.md)。
- `E0813` 表示键或元素类型不支持，`E0817` 表示方法名不受支持，`E0503` 表示参数类型不匹配。比如 `List<int>` 不能直接接收 `1.5`，要保存小数可改用 `List<float>`。这些错误发生在编译阶段，退出码为 65。

在发行包根目录运行 `sh tests/kun-containers.sh`，可复查所有 14 种容器类型、扩容、哈希冲突、查找失败、边界错误和鸡对象的存活与回收。
