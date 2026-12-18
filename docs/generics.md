# Kun 0.16 语言手册：泛型、枚举与匹配

0.16 在 Kun 源文件中提供泛型函数、泛型结构体、带数据的枚举、穷尽匹配以及 Option 和 Result。编译后仍使用 Chicken 的类型检查、KFC、链接器和虚拟机。以下示例均可在发行包根目录运行。

```sh
./bin/kun run examples/generics.kun
./bin/kun run examples/recover.kun
```

## 泛型函数和结构体

声明中的尖括号列出一个或两个类型参数，调用时提供具体类型。类型参数以大写字母开头，常用 T、U、K、V。使用点号读取字段。函数与结构体定义可以在调用位置之后，普通具名记录之间仍须遵守先声明被引用类型的顺序。

```text
struct Pair<T, U> {
    first: T
    second: U
}

fn identity<T>(x: T) -> T {
    return x
}

fn pair<T, U>(x: T, y: U) -> Pair<T, U> {
    return new Pair<T, U>(x, y)
}

fn main() {
    let p = pair<string, int>("游隼", 42)
    println(identity<string>(p.first))
    println(identity<int>(p.second))
}
```

编译器在一个编译单元中收集实际用到的具体类型，为每个不同的组合生成一份实现。同名模板与同一组类型参数重复使用已有实例。函数体按实例检查，例如 `x + x` 对 int 和 float 有效，若将 T 换成 bool 就会触发类型错误。没有使用的模板不会生成函数体。类型实参必须显式写出，暂不支持参数约束、可变参数泛型或自动推断调用处的尖括号。

## 用 Option 表达缺失

`Option<T>` 有两个分支。Some 携带一个 T，None 不携带值。字符串的空串、整数零和空句柄 none 仍然可以是合法的 Some 值。

```text
fn first<T>(xs: List<T>) -> Option<T> {
    return xs.try_get(0)
}

fn main() {
    let scores = List<int>()
    scores.push(0)
    match first<int>(scores) {
        Some(v) => println(v)
        None => println("没有记录")
    }
}
```

程序打印 0。也可显式构造 `let x: Option<int> = Some(42)`，或直接写 `Option<int>.None`。当有多个同族类型可选时，建议给变量加上类型或使用带类型前缀的构造器。

内置容器提供 7 种 List 和 7 种 Map 的具体实现。可使用 `List<float>()`、`List<ch>()` 与 `Map<string, int>()` 等写法。元素类型、方法、容量和查找语义见 [泛型容器手册](generic-collections.md)。

## 用 Result 交给调用者决定

`Result<T, E>` 的 Ok 携带 T，Err 携带 E。Result 是普通的可传递值。函数应先检查可预期的失败条件，再返回合适的分支。

```text
fn divide(a: int, b: int) -> Result<int, string> {
    if b == 0 { return Err("除数不能为零") }
    if a == -9223372036854775808 && b == -1 { return Err("整数溢出") }
    return Ok(a / b)
}

fn main() {
    let i = 0
    while i < 3 {
        match divide(42, i) {
            Ok(n) => println(n)
            Err(reason) => println(reason)
        }
        i = i + 1
    }
}
```

输出依次为“除数不能为零”、42、21。第一个分支不执行整数除法。未经检查直接计算 42 / 0 依旧是运行时故障。

标准库新增 `csv.try_read`、`csv.try_parse`、`string.try_int`、`string.try_float`。这些接口在输入异常时返回 Err，原有接口保留原来的退出语义。[可恢复错误指南](recovery.md)列出了输入范围与示例。0.16 没有通用异常捕获或自动传播运算符。

## 自定义枚举

枚举须在函数前声明。每个分支可以不带值，或携带一个指定类型的值。需要多个字段时可先定义一条记录，再把记录作为分支载荷。

```text
enum TrainingState {
    Waiting,
    Running(int),
    Failed(string)
}

fn main() {
    let state: TrainingState = TrainingState.Running(80)
    match state {
        Waiting => println("等待")
        Running(progress) => {
            print("进度 ")
            println(progress)
        }
        Failed(reason) => println(reason)
    }
}
```

枚举分支以大写字母开头。名字唯一时可以省略类型前缀。多个枚举都有相同的分支名时，构造和匹配都应使用 `类型.分支`。Some、None、Ok、Err 为系统保留分支。不能通过 new 直接填写枚举的内部字段。

## match 的执行规则

1. 先对被匹配的表达式求值一次，包括有副作用的函数调用。
2. 每个模式必须属于同一枚举。带值的分支写成 `Ok(v)` 或 `Ok(_)`。下划线表示忽略该值。
3. 分支之间可以用换行或逗号分隔。右侧可以是单条简单语句，也可以是花括号包围的代码块。要在分支内继续 match、if 或 while，请使用代码块。
4. 所有分支都要覆盖。也可以在一个或多个具名分支之后，用最后的 `_ => ...` 接收全部剩余分支。编译器拒绝漏项、重复项和不可到达的项。
5. 命中的分支只执行一次。绑定名仅在对应分支中有效，可以与其他分支或外层同名。普通 let 仍按函数管理。match 是语句，不直接作为表达式返回值。需要返回结果时，可在各分支写 return。
6. 可嵌套 Option、Result 和具名类型。要匹配多层数据，在外层取出载荷后再写一层 match。当前没有守卫表达式、嵌套模式或任意字面量模式。

## 实现边界

- 生成的具体类型和函数限定在模块内。公开的普通函数内部可以使用泛型、枚举和错误值，公开签名继续遵循 [0.15 模块 ABI](modules.md)。一个模块不能直接导出泛型模板或把枚举值、容器和 Result 跨模块传递。
- 单个泛型声明支持一到两个参数。每个编译单元最多 127 个具体实例和枚举类型，包含自动登记的 Option。单个枚举最多 62 个分支，合计最多 512 个分支。类型嵌套有深度保护。枚举不能直接递归包含自身。
- 普通变量和函数名继续使用小写标识符。模板参数及类型和分支名可使用上述大写写法。编译器保留 `__g` 前缀。
- 枚举使用带分支编号的记录。只有活动分支的数据被实际求值与写入，其他槽清零。引用由 KFC 跟踪。编译器为 match 生成的临时槽和绑定槽占用现有 63 个帧局部槽预算。局部引用可能一直保留到函数返回。
- 生成的专用代码计入既有的代码、堆和嵌套解释器容量限制。部分来自专用代码的诊断可能带编译器生成的名称或位置。

## 报错与测试

| 错误码 | 常见原因 |
|---|---|
| E0503、E0506 | 实参与形参、载荷或运算符类型不匹配 |
| E0526–E0528 | HCL 变体布局、编号或实参有误 |
| E0810–E0817 | 内部名字冲突、类型参数、实例数量、容器类型、导出范围或方法问题 |
| E0820–E0824 | 枚举声明、分支名称、构造器、载荷或匹配语法问题 |
| E0825 | 重复或不可到达的分支 |
| E0826 | 分支所属枚举不一致，或匹配对象的类型不正确 |
| E0827 | 有分支未被覆盖 |

运行 `sh tests/kun-generics.sh`、`sh tests/kun-enums.sh` 与 `sh tests/kun-containers.sh` 可分别验证模板、匹配和容器。完整的 [观测记录示例](../examples/recover.kun) 同时使用了这些能力。
