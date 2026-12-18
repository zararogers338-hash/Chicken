# std.os · 进程信息、参数与时钟

```text
import std.os

fn main() {
    let start = os.monotonic_ms()
    match os.arg(0) {
        Ok(name) => println(name)
        Err(_) => println("未提供鸟名")
    }
    os.sleep_ms(15)
    print("经过毫秒数 ")
    println(os.monotonic_ms() - start)
}
```

将程序保存为 `hello.kun`。分隔符 `--` 后的每个参数都会按原顺序交给程序，包括空字符串和以连字符开头的值。第 0 项是调用者提供的第一个参数，不包含可执行文件名。

```sh
./bin/kun run hello.kun -- "黑脸琵鹭"
./bin/kun debug hello.kun --continue -- "黑脸琵鹭"
./bin/kun build hello.kun ./hello
./hello "黑脸琵鹭"
```

Egg 项目使用 `egg run -- 鸟名`。VS Code 的 launch.json 可写 `"args": ["黑脸琵鹭"]`，一个元素对应一个参数。参数值直接传递，调试器不会把字符串当作 shell 指令。

| 调用 | 返回值 | 说明 |
|---|---|---|
| `os.pid()` | int | Linux 进程号，在子进程中会变化 |
| `os.argc()` | int | 程序参数数量 |
| `os.arg(i)` | Result<string, string> | 按 0 起始下标取值，最大下标 65535，越界返回 Err |
| `os.env(name)` | Result<string, string> | 区分已设置的空值和不存在的变量，名称不能包含等号或 NUL |
| `os.cwd()` | Result<string, string> | 进程当前工作目录，最多 4095 字节 |
| `os.unix_ms()` | int | 自 Unix 纪元以来的毫秒时间，可能随系统时钟调整 |
| `os.monotonic_ms()` | int | 单调时钟，适合用差值测量经过时间 |
| `os.sleep_ms(ms)` | int | 暂停当前进程。成功为 0，参数错误或系统错误为负值 |

参数和环境值单项最多为 65536 字节，超出返回 Err。Linux 文件名、参数和环境变量可能包含非 UTF-8 字节。交给按码点处理的函数前，可以使用 `string.valid` 检查。休眠会受到系统调度影响，实际经过毫秒数可能大于请求值。按需读取具体环境变量，避免把凭据等内容写入日志。

在发行包根目录运行 `sh tests/os18.sh`，可验证命令行参数、调试参数、系统时间、环境值、独立 ELF、虚拟机、自解释器与 Egg 项目。
