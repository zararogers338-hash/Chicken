# 坤语言集合库

本页保留 std.collections 的原有接口。0.16 的 `List<T>` 和 `Map<string, T>` 无需导入，参见[泛型容器](generic-collections.md)。

在程序开头写 `import std.collections`。本版提供整数动态列表、双端队列、字符串到整数的字典和字符串集合。所有容器按引用传递，修改会反映在指向同一容器的其他变量上。

## 统计每个名字出现的次数

```text
import std.collections
import std.string

fn main() {
    let birds = string.split("母鸡,公鸡,母鸡", ",")
    let counts = collections.map()
    let i = 0
    while i < len(birds) {
        let key = birds[i]
        let n = collections.get(counts, key, 0)
        collections.put(counts, key, n + 1)
        i = i + 1
    }
    println(collections.get(counts, "母鸡", 0))
    println(counts.size)
}
```

第一行输出母鸡的出现次数 2，第二行输出不同名字的数量 2。

## 动态列表与队列

`collections.list()` 与 `collections.queue()` 都会创建空的 `int_list`，初始容量为 8。下表省略前缀 `collections.`。

| 调用 | 行为 |
|---|---|
| `push(q, v)`、`unshift(q, v)` | 分别在尾部或头部插入整数 |
| `pop(q)`、`shift(q)` | 分别取出并移除最后或第一个整数 |
| `at(q, i)`、`update(q, i, v)` | 读取或更新从 0 开始的逻辑位置 |
| `sort(q)` | 就地按升序堆排序，不保证相同元素的稳定顺序 |
| `array(q)` | 返回独立的 ints 数组快照，按当前逻辑顺序排列 |
| `q.size` | 当前元素数量 |

队列以环形缓冲区实现。容量不足时按两倍扩展，最多容纳 131,072 个元素。使用 push 和 shift 可实现先进先出，使用 push 和 pop 可实现栈。空容器取出元素、下标越界和超过容量都会报告错误并以状态 65 退出。访问前请检查 size。

## 字典与集合

`collections.map()` 创建 `str_map`。键是 string，值是 int，按字符串内容判断相等。空串、中文和含零字节的键都可使用。

| 调用 | 行为 |
|---|---|
| `put(m, key, value)` | 插入或更新。更新既有键不增加 size |
| `get(m, key, fallback)` | 查不到时返回用户提供的默认整数 |
| `has(m, key)` | 判断键是否存在，即使键对应的值为 0 |
| `remove(m, key)` | 删除并返回是否确实删除了一个键 |
| `keys(m)` | 返回当前键的独立 strs 快照，顺序不保证固定 |
| `m.size` | 当前有效键的数量 |

字典用线性探测处理哈希冲突。删除保留探测路径，释放原字符串引用。插入时会按负载扩容，或重建表来清理删除留下的空位。表最多 65,536 个槽，负载上限为 75%，因此最多 49,152 个有效键。

`collections.set()` 创建 `str_set`。add(s, key) 首次加入返回 true，重复加入返回 false。contains(s, key) 判断成员资格，discard(s, key) 删除并返回是否曾存在，count(s) 返回元素数。

容器的底层数组和索引是内部状态。请通过以上接口修改，不要直接改写这些字段。扩容时新旧数组会同时存在，实际可用容量还受 [KFC 托管堆](kfc.md) 限制。

[源代码](../stdlib/kun/collections.kun)　[回归测试](../tests/std-collections.sh)
