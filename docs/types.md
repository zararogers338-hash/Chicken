# Chicken 0.14.0 基础类型手册

在 HCL 源文件的第一条声明写 `(typed)` 即可启用静态检查。文件开头可以有注释和空行。没有这条声明的 0.11 程序继续使用原来的 u64 算术、条件和调用约定。若要迁移已有程序，先给函数参数和返回值加上类型，再处理有符号和无符号运算的区别。

## 五分钟上手

```sh
./bin/chicken new --typed coop
./bin/chicken check coop/main.chh
./bin/chicken run coop/main.chh
./bin/chicken format coop/main.chh > coop/edited.chh4
./bin/chicken build coop/edited.chh4 ./first
./first
```

新项目包含两个内容等价的源文件。修改可读文件后，用 format 重新生成四图符版本。两种源码都会进入同一个类型检查器。

```lisp
(typed)
(struct point (float x) (float y))

(fn main ()
    (let p (new point 3.0 4.0))
    (let (int shift) (- 1 2))
    (put p x (+ (field p x) (as float shift)))
    (print (call norm2 p))
    (putc 10))

(fn norm2 ((point p)) float
    (let x (field p x))
    (let y (field p y))
    (return (+ (* x x) (* y y))))
```

上例输出 `20.0`。它先把点的横坐标从 3 改为 2，再计算 2² + 4²。更多示例见 [综合演示](../examples/types-high.chh) 和 [鸡对象演示](../examples/typed-aviary.chh)。

## 基础值

| 类型 | 示例 | 语义 |
|---|---|---|
| `int` | `-7`、`42`、`9223372036854775807i` | 有符号 64 位整数。加减乘溢出时停止。整数除法向零截断，余数与被除数同号。 |
| `uint` | `0u`、`18446744073709551615u` | 无符号 64 位整数。默认模 2⁶⁴ 回绕。使用 `run --checked` 或 `build --checked` 检查加减乘。 |
| `float` | `-0.5`、`3.141592653589793` | 有限 IEEE 754 binary64，支持有符号零和次正规数。非有限值和除零产生运行时错误。 |
| `bool` | `true`、`false` | 条件必须是布尔值。and 和 or 从左到右短路求值。 |
| `byte` | `(as byte 65)` | 0 到 255，越界拒绝。 |
| `string` | `"三只鸡"` | UTF-8 字节串，可含 NUL。len 返回字节数，at 返回 byte。按内容比较。 |
| `ch` | `(hen)`、`(cock)`、`(basket)`、`none` | 有代次的鸡对象句柄。none 表示空句柄。 |

无后缀的非负整数字面量沿用原编码，最大为 4294967295。较大的正整数使用 i 或 u 后缀。负整数可省略 i。数值类型不自动混算。比如 `(+ 1 2.0)` 报 E0503，改为 `(+ (as float 1) 2.0)` 即可。

十进制浮点字面量的小数点两侧都要有数字，最多 18 位小数，移除小数点后的整数不超过 2⁵³。暂不接受科学计数法输入。编译器将分子和 10 的幂精确转换为 binary64 后做一次除法。打印至多保留 15 位有效数字，采用最接近值、正中时取偶的舍入方式，整数部分保留 `.0`。较大和较小的值会以科学计数法显示。打印文本用于查看结果，无法保证重新输入后逐位还原。四图符源码直接保存浮点位模式。

## 按位读写有限浮点数

Kun 的 `float.bits(x)` 接受 float，返回一个 uint 位模式。`float.from_bits(u)` 接受 uint，返回相同位模式的 float。两个方向都保留符号位和次正规数。输入无穷或 NaN 的位模式会触发 E0314，即使调用者没有使用返回值。类型化 HCL 的对应写法是 `(fbits x)` 和 `(fdata u)`。这两个操作使用现有指令，字节码格式不变。

```text
fn main() {
    let x = float.from_bits(9223372036854775808u)
    println(x)
    println(float.bits(x))
}
```

上例先输出 `-0.0`，再输出 `9223372036854775808`。若模块显式导入了名为 `float` 的别名，模块调用保持原有含义。可用其他别名来访问这两个内置操作。[FFI 接口](ffi.md)仍然按原约定将两种零归一化为正零。

## 表达式、函数和分支

- `(let x -3)` 推断 x 为 int。`(let (float scale) 0.5)` 显式指定 float。后续 set 必须保持同一种类型。
- `(fn f ((int x) (bool active)) int ...)` 先声明参数，再写返回类型。有返回值时，每条可到达函数末尾的路径都必须给出结果或退出。支持前向调用、递归和嵌套调用。
- 不写返回类型表示无结果，可直接结束或用 `(return)`。调用语句写成 `(drop (call f ...))`。无结果的表达式不能用于初始化变量。
- int、uint 和 float 支持同类型的 `+`、`-`、`*`、`/`、`<`、`=`。取余 `%` 仅接受整数。byte 支持 `<` 与 `=`。bool、string、ch 支持 `=`。比较的结果均为 bool。
- 条件示例为 `(if (and ready (not done)) (do ...) (do ...))`。分支和循环继续执行 [0.11 确定赋值检查](diagnostics.md)，即使常量条件也会检查两边的类型。
- `(as int e)`、`(as uint e)`、`(as float e)` 支持数值间转换。浮点转整数先检查值域，再向零截断。整数转浮点可能损失低位精度。转 byte 仅接受整数和 byte。句柄、布尔值和引用不能通过 as 伪装成数值。

## 数组、字符串与结构体

```lisp
(typed)
(fn main ()
    (let (floats xs) (array float 2))
    (store xs 0 1.25)
    (store xs 1 2.5)
    (print (+ (at xs 0) (at xs 1)))
    (putc 10))
```

数组元素 int、uint、float、bool、byte、string、ch 分别对应数组类型 `ints`、`uints`、`floats`、`bools`、`bytes`、`strs`、`chs`。新建数组初值为数值零、false、空字符串或 none。使用 `(resize xs n)` 得到新长度的独立数组，原有别名不变。数组下标和长度接受整数或 byte。数组保留运行时越界检查。字符串只读，可变缓冲区请用 `(array byte n)`。

结构体必须在函数前声明，允许 1 到 63 个具名字段。字段可引用先前声明的结构体。构造时按字段顺序提供全部初值。使用 `(field p x)` 读取、`(put p x value)` 写入。不同名字的结构体即使字段完全相同也不能互相赋值。数组与结构体按引用传递，赋值不会深拷贝。当前不支持递归布局和结构体数组。0.16 的泛型与变体语法见[泛型手册](generics.md)。

## 鸡对象和文件

typed 模式下，ch 参数、let 推断出的 ch 局部和 letch 局部都会登记到活动帧根。调用 `(kfc)` 时回收不可达的鸡。使用 `(hatch mother none none)` 表示单亲孵化。alive、grow、has、teach 和 link 返回 bool。link 的弱引用标记使用 bool，性状键和值使用 int。0.13 会自动保活作为参数的临时句柄、结构体内的 ch 字段及 chs 数组元素。详见 [KFC 2.0](kfc.md)。

open 和 create 的路径是 string。文件描述符、getb、send、close、readn、writen 的结果为 uint。send 接受 byte，readn 和 writen 接受 bytes，writen 的长度参数为 uint。text 可输出 string 或 bytes。错误值和短读写约定见 [HCL 手册](high.md)。

## 分开编译

```lisp
# main.chh
(typed)
(extern twice 17 (int) int)
(fn main () (print (call twice -7)) (putc 10))
```

```lisp
# math.chh
(typed)
(lib)
(export double 17)
(fn double ((int n)) int (return (+ n n)))
```

```sh
./bin/chicken object main.chh main.cho
./bin/chicken object math.chh math.cho
./bin/chicken link app.cvm main.cho math.cho
./bin/chicken run app.cvm
```

输出为 `-14`。extern 的参数类型按顺序列出。无返回值时省略最后的返回类型。编号、参数个数、每个参数的类型和返回类型都必须一致。链接器在发布字节码前拒绝不匹配的接口。跨模块参数和结果可用六种基础值类型及对应的数组。结构体、ch 和 chs 目前限在本编译单元内。旧模块之间仍可链接，typed 与未标注的接口之间不做隐式互通。

## 错误速查

| 错误码 | 检查内容 |
|---|---|
| E0501–E0504 | 数值字面量、typed 声明、类型不一致、未知类型 |
| E0505–E0510 | 无结果表达式、运算符、索引、文本与打印类型、分支返回值 |
| E0511–E0519 | 结构体、字段、构造参数、数组、转换和保留字 |
| E0520–E0522、E0525 | 输入缓存、字段或参数数量、重复模式声明、跨模块类型 |
| E0312–E0314 | 数值转换超界、有符号溢出、非有限浮点值 |
| LINK 3、LINK 4 | 符号未解析或参数个数不符、签名不匹配或类型记录不合法 |

静态错误返回 65，数值故障返回 70。部分底层数值异常仅给出错误码和原因，使用 `chicken trace` 可查看相关源码调用栈。typed 前端双遍扫描以支持前向调用，声明后的输入缓存上限约 5.33 MiB。旧模式仍按流处理。普通数组和结构体由 KFC 2.0 管理。
