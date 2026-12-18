# 坤语言 0.20 · 对象、泛型、闭包和错误传播

在发行包根目录中进入终端。新增语法需要 Python 3.10 或更高版本，只用标准库。类型检查、内存管理、字节码生成和执行仍走 Chicken 工具链。用 `kun expand` 可以直接看到交给自举前端的普通坤语言。

```sh
./bin/kun run examples/abstractions.kun
./bin/kun expand examples/abstractions.kun
./bin/kun run examples/propagate.kun
```

第一个程序打印“小黑子 产蛋数 3”，随后是一声鸡叫、两声鸭叫，以及 94 和 99。第二个示例从三份 JSON 中提取观测数，遇到负数返回错误，其余记录仍可处理。

## 结构体与方法

```text
struct Chicken {
    eggs: int
}

impl Chicken {
    fn hatch() -> Chicken {
        return new Chicken(0)
    }

    fn lay(self) {
        self.eggs = self.eggs + 1
    }
}

fn main() {
    let hen1 = Chicken.hatch()
    for i in 0..3 {
        hen1.lay()
    }
    println(hen1.eggs)
}
```

方法有两种写法。第一个形参是 self 时，使用实例名调用，例如 `hen1.lay()`。省略 self 时，使用类型名调用，例如 `Chicken.hatch()`。两者都会展开为有具体类型的函数。结构体保留引用语义，因此方法内写入字段对调用者可见。当前支持在本模块定义的普通结构体。可使用首字母大写的结构体名。

## 接口和约束

[完整示例](../examples/abstractions.kun)声明 Animal 接口并给 Chicken 和 Duck 分别实现 speak。

```text
interface Animal {
    fn speak(self) -> string
}

struct Chicken { eggs: int }
struct Duck { name: string }

impl Animal for Chicken {
    fn speak(self) -> string { return "咯咯咯" }
}

impl Animal for Duck {
    fn speak(self) -> string { return "嘎嘎嘎" }
}

fn ask(x: Animal) {
    println(x.speak())
}

fn announce<T: Animal>(x: T) -> string {
    return x.speak()
}

fn main() {
    let a: Animal = new Chicken(0)
    ask(a)
    a = new Duck("绿头鸭")
    ask(a)
    println(announce(new Chicken(1)))
}
```

- **接口参数**接收实现该接口的具体值。程序运行时根据实际对象选择对应方法。编译器在同一个模块内收集实现，生成带类型标签的枚举和穷尽匹配。赋值、返回或传参时可隐式转换，也可以显式写 `Animal(hen1)`。
- **受约束的泛型**在编译期检查接口实现，按用到的具体类型生成专门的函数体。可以写 `announce(bird)`，也可以写 `announce<Chicken>(bird)`。未受约束的泛型仍复用原先的实例化器。
- 函数形参给出的 T、List<T> 等信息可用来推断本地泛型调用的类型实参。遇到缺少信息的表达式，请写出显式类型。现阶段的接口是封闭集合，需有本模块内的实现。方法不能再声明自己的泛型参数，不支持类继承、方法重载或运行时添加实现。跨模块可使用导出普通参数和返回值的 pub fn 包装器。

## 闭包、列表和遍历

```text
fn offset(delta: int) -> Fn<int, int> {
    return (x: int) => x + delta
}

fn main() {
    let scores = [72, 85, 93, 60, 98]
    let plus = offset(1)
    let result = scores.filter(x => x >= 90).map(plus)
    for score in result {
        println(score)
    }
}
```

结果为 94 和 99。列表字面量会生成 `List<T>`，可在空列表前写类型，如 `let xs: List<int> = []`。filter 需要布尔谓词，map 可把元素改成另一种支持的类型。两者返回新列表，按顺序立即执行。函数参数和返回值都可以使用 `Fn<输入,输出>`。闭包的环境随值一起保存，所以 offset 返回后仍保有 delta。标量捕获创建闭包时的值，数组、列表和记录捕获引用。KFC 追踪环境中的堆引用。

本版支持单参数、单表达式的闭包，输入和返回类型限 int、uint、float、bool、byte、string 和 ch。可用 `let f: Fn<int,int> = x => x + 1` 指定签名。暂不支持闭包捕获另一个闭包、块体或直接修改被捕获的标量。复杂计算可以提取成有明确返回类型的普通函数。

`for i in a..b` 从 a 开始，直到 b 之前，步长为 1，两端各求值一次。遍历列表和原生数组时在循环开始记录长度，按下标取元素。遍历 string 得到 UTF-8 字节。不要在循环中缩短正在遍历的容器。循环变量退出作用域后不可用。

## 通过 ? 返回错误

```text
import std.json

fn read_count(source: string) -> Result<int, string> {
    let doc = json.parse(source)?
    return doc.int(doc.get(0, "count"))
}

fn main() {
    match read_count("{\"count\":5}") {
        Ok(n) => println(n)
        Err(reason) => println(reason)
    }
}
```

`?` 把 Ok 或 Some 的值取出。遇到 Err 或 None 时立即离开当前函数。调用表达式仅求值一次，Result 的错误类型需要一致。函数本身必须返回相同一族的 Result 或 Option。这里的 doc.get 和 doc.int 会展开为 json.get 和 json.int。

建议将可能失败的调用单独写在 let 初始化中。短路表达式右侧、循环条件和列表转换中存在多重副作用时，请先写成独立语句。错误传播不会自动关闭套接字、数据库或动态库句柄，这些资源仍需显式释放。

## 检查、调试与诊断

- `kun expand FILE.kun` 输出展开后的源码供检查。生成的临时名字不保证跨版本稳定。命令本身不代替 `kun check`。
- `kun format` 仍输出规范四图符。日常源码排版使用 `kun fmt`。
- 诊断会映射回原始行。自动生成的匹配、类型和辅助函数可能指向相应语句开头，调试栈里也可能看到内部生成的名字。需要精确单步时可单独保存展开结果并调试。
- E0901 至 E0903 涉及方法、接口和泛型约束。E0904、E0905 和 E0906 分别涉及遍历、闭包与错误传播。原有类型检查诊断仍然有效。
- 在发行包根目录执行 `sh tests/abstractions20.sh` 和 `sh tests/closures20.sh` 可复查上述行为。
