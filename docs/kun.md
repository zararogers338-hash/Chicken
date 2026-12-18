# 坤语言入门

第三预览版的等价器可通过终端命令 [kun equiv](equiv293.md) 使用。编译器优化见[循环分析](preview3.md)。

0.29 预览版提供 [B-29 原生编译](b29.md)与 [Egg 项目支持](b29-egg.md)。

0.27.1 改进[普通程序的原生性能](native271.md)，附带与 JavaScript 的对照测试（历史归档）。

0.27 新增[连续数组与矩阵](num.md)、[SIMD 与多核](kernels27.md)和[数据表](table.md)。

0.26 新增[流式数据集](dataset.md)、[嵌套字段读取](json26.md)和[单文件启动器](launch26.md)。

0.25 更新见[字典](maps25.md)、[JSON 原生路径](json25.md)和[首次编译](compile25.md)。

0.24 新增[寄存器后端](native24.md)和[编译缓存](cache.md)。此前更新见[对象与抽象](abstractions.md)、[协程与事件循环](async.md)、[中间表示与优化](optimizer.md)、[C 外部函数接口](ffi.md)。扩展语法的编译步骤需要 Python 3.10 以上版本。

0.19 新增 [JSON、HTTP、正则表达式、日期时间和 SQLite](applications.md)。

0.18 新增[系统调用、文件、TCP 和进程并发](system.md)四个标准库模块。

0.17 新增[编辑器支持](editor.md)、[补全与导航](completion.md)、[源码格式化](format.md)和[源码调试](debugger.md)。

0.16 增加 [泛型与枚举](generics.md)、[List 与 Map](generic-collections.md) 和[可恢复错误](recovery.md)。普通变量名、字段名和函数名沿用小写规则，类型参数与枚举分支可用大写开头。match、enum 和 __g 前缀保留给编译器。

坤语言（Kun）是这套工具链中面向开发者的高级语言。鸡语言（Chicken）提供底层指令、四图符编码、虚拟机、原生代码生成和 KFC 2.0。0.19 使用英文关键字、花括号和中缀表达式。源文件扩展名是 `.kun`。

## 在终端里写第一个程序

在 Linux x86-64 或 WSL2 Ubuntu 中进入解压后的目录。Windows 解压工具可能不保留执行位，遇到权限问题时先运行 `chmod +x bin/kun* bin/chicken* bin/chickenc seed/egg seed/egg-system seed/egg-app`。

```sh
./bin/kun doctor
./bin/kun new hello
./bin/kun run hello/main.kun
```

创建的 `hello/main.kun` 如下。

```text
fn add(a: int, b: int) -> int {
    return a + b
}

fn main() {
    let answer = add(20, 22)
    println(answer)
}
```

输出为 `42`。修改数字后可直接再次运行。生成独立程序时选择一个还不存在的输出路径。

```sh
./bin/kun check hello/main.kun
./bin/kun build hello/main.kun ./hello-app
./hello-app
```

## 用户模块和包

使用 `pub fn` 或 `export fn` 导出函数。导入项目文件可写 `import local.util as u`，随后通过 `u.double(21)` 调用。项目可在 Egg.toml 声明依赖，使用 `egg install` 解析并安装。参见 [模块手册](modules.md) 和 [Egg 命令](egg.md)。

## 标准库导入

在文件开头写 `import std.math`，就可以调用 `math.sqrt(9.0)`。运行 `./bin/kun std` 查看清单。详见 [0.14 标准库指南](stdlib.md)，包括数学、随机数、UTF-8 字符串、集合、CSV 与鸡器学习扩展。

## 语法

- 程序由可选的导入和顶层 `fn`、`struct` 声明组成，入口是无参的 `fn main()`。允许前向调用和递归。代码块使用花括号。语句可用换行或分号隔开。括号与方括号内可以换行。
- 参数使用 `name: type`，返回类型使用 `-> type`。函数无结果时省略返回类型。声明 `let n = 42` 会推断类型，也可写 `let n: int = 42`。重新赋值写 `n = n + 1`。局部名称在函数内唯一。
- 变量名和函数名以小写英文字母或下划线开头，后面可接数字，最多 24 字节。字符串和注释可包含中文。注释用 `//`、`#` 或 `/* ... */`。
- 使用 `int`、`uint`、`float`、`bool`、`byte`、`string`、`ch` 和具名结构体。数字写法包括 `-3`、`12u` 和 `0.5`。不同数值类型间需显式转换，例如 `float(n)`、`int(3.75)`。负号可直接用于数值字面量。浮点变量取负时写 `0.0 - x`。
- 运算符从低优先级到高优先级依次为 `||`、`&&`、`== !=`、`< > <= >=`、`+ -`、`* / %` 和一元 `!`、`-`。逻辑运算短路。当前 `a > b` 和 `a <= b` 通过交换比较操作数实现，右侧先求值。两边都有读文件、修改对象等副作用时，先按所需顺序赋给局部变量。
- 选择和循环使用 `if`、`else if`、`else`、`while`。条件必须为 bool。函数调用直接写 `add(20, 22)`。内置操作名优先解析，请避免用作自定义函数名。
- `print(x)` 输出单个值，`println(x)` 另加换行，`println()` 输出空行。字符串使用双引号。
- `array(int, n)` 创建数组，`a[i]` 读取，`a[i] = x` 写入。使用 `a = resize(a, n)` 替换为新数组。结构体用 `new point(3.0, 4.0)` 构造，字段用 `p.x` 访问。
- 通过 `hen()`、`cock()`、`basket()`、`hatch(mother, father, rule)` 创建鸡对象。KFC 2.0 自动管理引用。也可调用 `kfc()`、`gcstep(64)`、`live()`、`blocks()` 进行回收和观察。

## 四个可以运行的例子

| 程序 | 演示内容 | 预期结果 |
|---|---|---|
| [add.kun](../examples/add.kun) | 函数、参数、加法 | 42 |
| [factorial.kun](../examples/factorial.kun) | 条件与递归 | 40320 |
| [points.kun](../examples/points.kun) | 浮点、结构体、数组和循环 | 25.0 和 20.0 |
| [first-chick.kun](../examples/first-chick.kun) | 篮球仲裁、孵化和手动回收 | 小鸡出生了！和 100 |

```sh
./bin/kun run examples/first-chick.kun
./bin/kun trace examples/add.kun
./bin/kun run --checked examples/points.kun
```

`--checked` 对无符号加减乘开启越界检查。有符号整数始终检查溢出。前端语法和词法错误为 E0601，随后沿用 Chicken 的类型、赋值与运行时检查。编译错误返回 65，运行故障通常返回 70。定位使用原文件的行号和 UTF-8 字节列，从 1 开始。

## 转换成鸡语言

```sh
./bin/kun format examples/add.kun > answer.chh4
./bin/chicken run answer.chh4
```

对单文件程序，format 将等价程序写到标准输出，内容仅含四种图符和分隔空白。它不会保留注释与原排版。多文件程序的 format 只导出入口单元，若要直接交付整个程序请用 build 或 bytecode。不要把输出重定向回输入文件。旧的 `.chh`、`.chh4`、`.feed` 和 `.ch` 仍能使用原来的 Chicken 命令。也可直接用 `./bin/chicken run examples/add.kun`。

## 实现与范围

Kun 前端的词法分析、表达式优先级解析、声明和语句转换均使用 Chicken 高级源码编写。它把输入变成带原始坐标的 typed HCL。专用的 Kun 编译入口读取这些坐标，沿用 Chicken 的类型检查、核心编译器、KFC 和运行时。通常只需预编译工具。重新构建时，在包根目录运行 `sh build-kun.sh`。修改 src/kun-*.chh 或 src/kun-bind.kun 后，运行 `sh build-kun.sh --refresh` 同步规范四图符源码。修改词法分析器或共用头文件后，还须执行 `sh build-eggfile.sh --refresh`。执行 `sh tests/test.sh` 将重建整套工具并运行回归测试。

0.19 支持独立编译的用户模块、依赖包和项目测试。关键字仍使用英文。源文件限制 131,072 字节、32,768 个词法单元，字符串字面量解码后最多 256 字节。使用深层嵌套或大量坐标标注时，仍受后端代码大小、栈和 typed 输入缓存限制。参见 [类型手册](types.md) 和 [KFC 2.0](kfc.md)。
