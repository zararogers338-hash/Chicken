# Kun 0.16 原生模块

0.16 可以在模块内部使用泛型与枚举，也允许公开函数在函数体内部调用泛型代码。公开签名的类型范围未变，特殊化类型和枚举不能直接跨越模块边界。

一个 .kun 文件是一个编译单元。使用 pub fn 公开函数，普通 fn 只在当前文件可见。外部调用按导入别名和函数名解析。编译器自动分配链接编号，用户不需要手写 extern 或填写符号编号。

## 不创建项目也能用

创建两个相邻的文件。

**arithmetic.kun**

```text
fn factor() -> int { return 2 }
pub fn double(x: int) -> int {
    return x * factor()
}
```

**main.kun**

```text
import local.arithmetic as calc

fn main() {
    println(calc.double(21))
}
```

将工具链的 bin 目录加入 PATH 后运行以下命令。只有最后一条需要目标文件已生成。

```sh
kun check main.kun
kun run main.kun
kun build main.kun ./app
./app
```

程序输出 42。如果把调用改为 `calc.factor()`，编译器会在 main.kun 的调用位置拒绝访问。可以直接试用发行包中的 [多文件示例](../examples/modules/main.kun)。

## 名字与查找规则

| 写法 | 含义 |
|---|---|
| `import local.stats` | 源码根目录下的 stats.kun。通过 stats.mean(...) 调用 |
| `import local.util.stats as s` | 根目录下的 util/stats.kun。通过 s.mean(...) 调用 |
| `import stats` | 优先选择 Egg.toml 声明的直接依赖 stats。没有该依赖时，查找根目录的 stats.kun |
| `import flock_stats as stats` | 导入包 flock-stats 公开的 src/lib.kun 接口。包名中的短横线转为下划线 |
| `import std.math`、`import chicken.ml` | 随工具链提供的库，沿用原有导入方式 |

独立程序以入口文件所在目录为根。Egg 项目以包内 src/ 为根，即使从 tests/ 或某个子目录里的文件导入也一样。路径逐段按标识符解析，不接受文件扩展名、斜杠或任意相对路径。导入另一个包时仅能看到该包入口的公开函数。间接依赖不会自动成为直接依赖。

每个文件的导入必须放在其他声明之前。默认别名是最后一段，使用 as 可显式命名。两个不同模块允许定义同名私有函数。多个别名导入同一源文件只编译一次。内置模块短名、local、std、chicken 及部分语言关键字不能用作用户模块别名。保留 `__egg_` 前缀供编译器生成外部符号。禁止循环导入，文件内部可递归和前向调用。

`export fn` 与 `pub fn` 等价。支持公开的参数和返回类型包括 int、uint、float、bool、byte、string 以及其数组类型。无结果函数省略箭头。ch、chs 和具名结构体仍限在本编译单元内，暂不提供跨模块结构体、共享全局变量或自动再导出。

## 编译时发生了什么

1. 用 typed HCL 实现的 Kun 前端逐文件分析词法和语法，生成公开签名、导入和调用位置记录。注释与字符串中的 import 不会变成依赖。
2. Linux 驱动从入口发现依赖图，处理别名与可见性。从 Preview 4 起，入口排第一，其他模块按照规范路径的字节顺序排列。驱动按此顺序分配源文件编号和 0 到 127 的公开接口编号。单个模块内的公开函数仍使用声明顺序。
3. [用 Kun 实现的绑定器](../src/kun-bind.kun) 将各文件的接口绑定为 typed HCL 的 extern 和 export。每个文件独立交给类型检查器和对象生成器，得到 CHO1 对象。导入的用户源码不会拼接进调用方。
4. Chicken 链接器检查参数数量、参数类型和返回值，完成符号重定位。入口对象排在首位。运行目标是 CHV1 字节码，或带 CHN2、CHN3 的原生 ELF。

单次构建最多 128 个模块、128 个公开函数。旧的单文件编译与标准库展开方式保持兼容。最终代码受 VM 指令数上限约束，特别是多个模块各自使用较大标准库时。源文件不支持符号链接形式的导入。Egg 内部的构建驱动依赖 Linux 文件工具，详见 [Egg 手册](egg.md)。

## 输出、缓存和跟踪

- `kun bytecode main.kun app.cvm` 生成完整链接的字节码。用 `kun run app.cvm` 运行。独立交付可用 `kun build main.kun app`。
- `kun format main.kun` 输出入口编译单元的规范四图符 HCL，`kun object main.kun main.cho` 输出入口对象。外部引用需要同一模块图对应的库对象。不同构建图的数字编号可能不同，分发源码库请用 Egg。需要单文件交付时使用已链接的 .cvm 或 ELF。
- `egg build --verbose` 显示编译或命中缓存的模块。缓存键包含编译器指纹、前端输出、入口模式和解析后的接口。实现变化而签名不变时，调用方对象可复用。每次构建会检查缓存字节摘要并重新链接。缓存位于 .egg/cache，面向本机可信工作目录。调整入口的导入顺序，图中其他模块的编号保持稳定。增加、删除或重命名模块仍可能影响编号，进而触发重编。
- `egg build` 写入 .egg/build/objects.tsv，按链接顺序记录对象摘要、缓存内相对路径和对应源路径。更改模块图后应重新生成这份清单。
- `kun trace main.kun` 显示跨模块调用栈。命令行会还原导入文件名和实际行号。独立 ELF 与脱离源码的 .cvm 保留内部坐标，导入模块采用百万位文件编号，必要时从源码重新 trace。程序的退出码和标准输出保持原样。
- 导入图内的文件不会因 build 或 object 指定 --force 而被输出文件替换。

## 常见错误

| 编号 | 检查内容 |
|---|---|
| E0601 | import 的格式、别名、声明顺序、非法名称和保留前缀 |
| E0701 | 一个别名对应不止一条用户导入 |
| E0702 | 无法定位文件、未声明的包或尝试直接访问依赖包的内部文件 |
| E0703 | 被调模块没有公开指定函数 |
| E0704、E0705 | 重复导出或公开符号超过上限 |
| E0202、E0503、E0525 | 参数数量、类型不一致或使用了不能跨模块传递的类型 |

[前端回归](../tests/kun-modules-front.sh) 和 [工程回归](../tests/kun-project.sh) 分别验证语法、可见性、按模块定位、独立链接及输出保护。
