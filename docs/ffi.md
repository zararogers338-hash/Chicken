# std.ffi · 在坤语言中调用 C 共享库

0.23 的 `std.ffi` 通过 Linux x86-64 的 C 调用约定传值。用 `ffi.bind` 把函数名与签名绑定为可复用的句柄，每次调用前设置参数，结束后释放句柄并关闭库。动态库由当前进程加载，程序可以直接使用系统数学库或自己编译的共享对象。

**只加载自己编译或明确可信的库。** 加载共享对象时，系统就可能运行其初始化函数。库与应用拥有相同的进程权限。签名检查有助于发现传参错误，无法隔离本机代码、阻止崩溃或核实 C 源码是否忠实于作者的声明。

## 第一次运行

在发行包根目录执行下列命令。示例调用 `libm.so.6` 的 `hypot` 求两条直角边为 3 和 4 的三角形斜边长度，输出 5.0。

```sh
./bin/kun run examples/ffi.kun
```

[示例源码](../examples/ffi.kun)可以直接作为调用模板。

```text
import std.ffi

fn require(ok: bool) {
    if !ok {
        println(ffi.error())
        exit(1)
    }
}

fn main() {
    let lib = ffi.open("libm.so.6")
    require(lib > 0)
    let f = ffi.bind(lib, "hypot", "(f64,f64)->f64")
    require(f > 0)
    require(ffi.arg_float(f, 1, 3.0) == 0)
    require(ffi.arg_float(f, 2, 4.0) == 0)
    match ffi.call_float(f) {
        Ok(n) => println(n)
        Err(reason) => {
            println(reason)
            exit(2)
        }
    }
    require(ffi.release(f) == 0)
    require(ffi.close(lib) == 0)
}
```

每个参数位置从 **1** 开始。上例的签名 `(f64,f64)->f64` 表示两个 C double 参数，返回一个 double。库只在第一次打开共享对象时加载 libffi。其他标准库和普通程序可以在缺少 libffi 的环境里运行。

## 自己编译一个共享库

[ffi-birds.c](../examples/ffi-birds.c) 提供两个函数。[ffi-birds.kun](../examples/ffi-birds.kun) 演示了整数、浮点和中文字符串参数。以下命令在临时目录里构建插件，避免覆盖项目中的同名文件。

```sh
root="$PWD"
work="$(mktemp -d)"
cc -std=c11 -O2 -fPIC -shared examples/ffi-birds.c -o "$work/birds.so"
(
    cd "$work"
    "$root/bin/kun" run "$root/examples/ffi-birds.kun"
    "$root/bin/kun" build "$root/examples/ffi-birds.kun" ./report
    ./report
)
```

两次运行都应打印相同的两行内容。

```text
总质量 43.5 克
标签占用 10 字节
```

第一行计算 3 只鸟的总质量，平均每只 14.5 克。第二行统计字符串“游隼🐔”的 UTF-8 字节数，两个汉字各占 3 字节，鸡图符占 4 字节。

每个用户函数都需要一项由同一共享对象导出的签名。名字是 `kun_ffi_sig_` 加函数名，值为以 NUL 结尾的只读字符数组。下面是一个可编译的例子。

```c
#include <stdint.h>

const char kun_ffi_sig_total_grams[] = "(i32,f64)->f64";
double total_grams(int32_t birds, double average) {
    return birds * average;
}
```

声明必须是导出的数组，长度应恰好为签名字节数加一。导出一个保存地址的 `const char *` 变量会被拒绝。函数和声明应在同一 ELF 文件中定义，并且都要出现在动态符号表中。编写 C++ 插件时应导出具有 C 链接的函数与签名，避免名字改编，不能让异常穿过 C 接口。已有库可以另写一层短小的 C 包装函数来适配。

## 签名和数据类型

签名只接受下表中的小写类型名、半角逗号、圆括号与 `->`，不允许空白。无参数函数用 `()` 表示。例如 `()->void` 和 `(str,i32)->i64`。

| 签名 | C 类型 | Kun 输入 | Kun 结果 |
|---|---|---|---|
| i32 | int32_t | arg_int，越界时失败 | call_int |
| i64 | int64_t | arg_int，保留完整有符号范围 | call_int |
| f32 | float | arg_float，按 C float 精度舍入 | call_float |
| f64 | double | arg_float | call_float |
| str | const char * | arg_text，传入 UTF-8 文本副本 | 不允许返回字符串地址 |
| void | void | 不允许作为参数 | call_void |

浮点值必须有限，NaN 和无穷大返回错误。转换时正零与负零统一为 0.0。str 不接受内嵌 NUL 或无效 UTF-8。库函数只能在当前调用期间读取文本，不能释放、修改或在返回后继续使用这块缓冲区。当前接口不提供来宾任意地址、输出指针、可变参数、回调及结构体按值传递。

## API 速查

| 操作 | 返回 |
|---|---|
| `ffi.open(path)` | 打开库并返回正整数句柄，失败返回负值 |
| `ffi.bind(lib, symbol, signature)` | 核实函数签名并返回正整数绑定句柄 |
| `ffi.arg_int(f, pos, value)` | 设置第 pos 个整数，成功为 0 |
| `ffi.arg_float(f, pos, value)` | 设置第 pos 个浮点数，成功为 0 |
| `ffi.arg_text(f, pos, value)` | 复制文本并在末尾补 NUL，成功为 0 |
| `ffi.call_int(f)` | Result<int, string> |
| `ffi.call_float(f)` | Result<float, string> |
| `ffi.call_void(f)` | Result<int, string>，成功返回 Ok(0) |
| `ffi.reset(f)` | 丢弃已填写的参数，保留函数绑定 |
| `ffi.release(f)` | 释放参数及函数绑定，使函数句柄失效 |
| `ffi.close(lib)` | 关闭库，尚有绑定未释放时失败 |
| `ffi.error()` | 返回最近一次 FFI 错误文本 |

绑定时会校验签名格式和目标库提供的声明。设置参数时会检查位置、类型与数值范围。调用时还会检查参数是否齐备、返回类型是否匹配。由于这些信息来自运行时加载的库，签名碰撞及参数不匹配会在运行时报告。编译器仍静态检查 Kun 函数自身的参数类型。

- 对有效函数句柄，每次调用结束后会清空已设置参数。设置失败、调用失败也会丢弃本轮参数。可以重复使用函数句柄，下一次要重新设置所有参数。
- 对返回整数状态的操作，请在失败后、下一次 FFI 调用前读取 `ffi.error()`。三种 call 接口的 Err 会直接保存错误说明。输入参数与返回值可能合法地为负数，成功时这些数在 Ok 里。
- 每个函数句柄保存一套参数。不同协程如需同时准备同一函数的多组输入，应分别绑定，或在设置完全部参数并发起调用之前不让出执行权。本机函数同步执行，会占用当前线程。
- `task.fork()` 前应释放所有绑定并关闭库。若子进程继承了活动库句柄，运行时会拒绝子进程使用 FFI。父进程的句柄仍然有效。

## 环境与容量

- 目标为 Linux x86-64。Ubuntu 24.04 上的运行库为 `libffi8`，对应 `libffi.so.8`。重建运行时需要 `libffi-dev`，自行编译插件还需要 C 编译器。
- 系统数学库使用精确名字 `libm.so.6`。其内置单参数签名为 `(f64)->f64`，支持 sin、cos、tan、asin、acos、atan、sinh、cosh、tanh、sqrt、cbrt、exp、exp2、log、log2、log10、fabs、floor、ceil、trunc 和 round。双参数签名为 `(f64,f64)->f64`，支持 pow、hypot、atan2、fmod、fmin 和 fmax。
- 自定义共享对象必须用以 `./` 或 `/` 开头、以 `.so` 结尾的明确路径。相对路径从程序工作目录解析。路径最多 4095 个 UTF-8 字节，不能包含 NUL 和美元符号。生成应用时，编译器不会把外部共享库复制到可执行文件里。
- 每进程最多 16 个活动库句柄和 128 个活动函数绑定。符号名限 127 字节，签名限 96 字节。每次调用最多 16 个参数，同一个绑定准备发送的全部文本合计最多 65532 字节。

在发行包根目录执行 `sh tests/ffi23.sh` 可复查系统数学库、自建插件、混合类型、16 参数传递、句柄失效、非有限返回值、进程继承限制以及虚拟机、独立 ELF 与四图符回放。测试只加载系统数学库和当场从随包源码构建的测试库。
