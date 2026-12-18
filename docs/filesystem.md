# std.fs 文件与目录

在坤语言源码开头写 `import std.fs`。这组函数在 Linux x86-64 上操作实际文件，适用于 WSL2。它们通过 0.18 系统运行时调用内核，普通程序不需要外部脚本。工作目录是启动程序的目录，和源码文件所在位置可以不同。

## 写一份观察记录

将下面的程序保存为 `notes.kun`，在没有 `notes.txt` 的临时目录运行。第一步以独占方式创建新文件，第二步把新记录添加到末尾。最后将全部内容读回。再次运行时，开头的创建操作会返回错误，原文件保持原样。

```text
import std.fs

fn main() {
    let path = "notes.txt"
    match fs.write_text(path, "信天翁 3\n") {
        Ok(n) => println(n)
        Err(reason) => { println(reason); return }
    }
    match fs.append_text(path, "游隼 5\n") {
        Ok(n) => println(n)
        Err(reason) => { println(reason); return }
    }
    match fs.read_text(path) {
        Ok(content) => print(content)
        Err(reason) => println(reason)
    }
}
```

第一次运行输出以下内容。前两行分别是两次写入的 UTF-8 字节数，包括空格和换行符。

```text
12
9
信天翁 3
游隼 5
```

## 调用速查

路径、目标路径和文本参数均为 `string`。调用时省略下表中的类型注释。带 `Result` 的接口用 `match` 处理成功的 `Ok` 和失败的 `Err`。错误值是说明原因的字符串。

| 调用 | 返回类型 | 成功时的值 |
|---|---|---|
| `fs.read_text(path)` | `Result<string, string>` | 普通文件的全部 UTF-8 文本，空文件返回空串 |
| `fs.write_text(path, value)` | `Result<int, string>` | 新建文件并写入，返回字节数。目标存在时失败 |
| `fs.append_text(path, value)` | `Result<int, string>` | 追加到已有普通文件，返回本次写入的字节数。不会创建缺失文件 |
| `fs.size(path)` | `Result<int, string>` | 普通文件的逻辑字节数，包括稀疏文件中的空洞 |
| `fs.exists(path)` | `bool` | 可查询到目录项，包括符号链接本身 |
| `fs.is_dir(path)` | `bool` | 末级目录项是目录 |
| `fs.mkdir(path)` | `Result<int, string>` | 创建单层目录，返回 0。父目录需存在 |
| `fs.rename(path, dest)` | `Result<int, string>` | 同一文件系统内移动或改名，返回 0。目标已存在时失败 |
| `fs.remove(path)` | `Result<int, string>` | 删除单个文件或链接，返回 0。不会删除目录 |
| `fs.rmdir(path)` | `Result<int, string>` | 删除一个空目录，返回 0。非空目录或非目录都会失败 |

## 使用边界

- 路径使用 UTF-8，长度为 1 至 4095 字节，禁止内嵌 NUL。除根目录 `/` 外，末尾不带斜杠。绝对路径和相对路径都可用。空格和中文无需额外转义，不解析通配符、波浪号或环境变量。
- 查询、读取和追加不跟随末级符号链接。删除链接只删除链接本身，重命名链接也只移动链接本身。上级目录中的符号链接以及 `..` 仍按 Linux 的路径规则解析。请在可信目录中运行只接受可信路径的示例。
- `exists` 和 `is_dir` 在无法检查路径时也会返回 `false`。需要确定读写是否成功，应处理实际读写操作返回的 `Result`。即便事先检查过目标路径，其他进程也可能在两次调用之间改变目录内容。
- 文本保留内嵌 NUL 和原始换行，读写时验证 UTF-8。读取上限为 131072 字节，超过时返回 `Err`，不会返回被截断的内容。较大文件和二进制数据可使用已有的 `open`、`readn`、`writen` 和 `close` 分块处理。程序本身仍受 [KFC 堆容量](kfc.md)限制。
- 创建文件和目录请求权限分别为 0600 和 0700，实际权限受 umask 和挂载选项影响。文件和目录均不会被自动清理。删除操作不可撤销，库不提供递归删除。
- 写入采用分块循环，在短写后继续传输尚未写出的字节。磁盘写满或关闭文件失败时可能留下部分内容。多个进程同时追加时，每次系统写入使用追加模式，整段文本可能由多次系统写入组成。返回成功表示数据已交给操作系统并关闭文件，不承诺断电后持久保存。
- 改名使用 Linux 的 `renameat2` 配合 `RENAME_NOREPLACE`。跨文件系统或文件系统不支持该操作时会返回错误，不会尝试覆盖目标或复制后删除源文件。

在发行包根目录执行 `sh tests/fs18.sh` 可复查 VM 与独立 ELF 的行为。所有测试数据仅在测试的临时目录内创建。
