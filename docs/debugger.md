# Kun 0.29.0-preview.13 源码调试

0.29 预览版提供 [B-29 原生编译](b29.md)与 [Egg 项目支持](b29-egg.md)。

0.27.1 改进[普通程序的原生性能](native271.md)，附带与 JavaScript 的对照测试（历史归档）。

0.27 新增[连续数组与矩阵](num.md)、[SIMD 与多核](kernels27.md)和[数据表](table.md)。

0.26 新增[流式数据集](dataset.md)、[嵌套字段读取](json26.md)和[单文件启动器](launch26.md)。

0.25 更新见[字典](maps25.md)、[JSON 原生路径](json25.md)和[首次编译](compile25.md)。

0.24 新增[寄存器后端](native24.md)和[编译缓存](cache.md)。此前更新见[对象与抽象](abstractions.md)、[协程与事件循环](async.md)、[中间表示与优化](optimizer.md)、[C 外部函数接口](ffi.md)。扩展语法的编译步骤需要 Python 3.10 以上版本。

调试器在 Linux x86-64 或 WSL2 中运行，需要 Python 3.10 及以上版本，使用 Python 标准库。先保存源码。以下示例均从发行包根目录启动。

## 用一次函数调用学会单步调试

```sh
./bin/kun debug examples/add.kun
```

入口停在第 6 行，尚未执行 `let answer = add(20, 22)`。在调试提示符后逐个输入下表中的命令。

| 命令 | 观察结果 |
|---|---|
| `s` | 进入第 2 行的 `return a + b` |
| `bt` | 第 0 帧为 `add`，第 1 帧为 `main` |
| `locals` | `a = 20`，`b = 22` |
| `finish` | 返回调用者，停在第 7 行 `println(answer)` |
| `p answer` | `answer = 42` |
| `c` | 程序输出 42，进程正常退出 |

也可以从第 6 行直接输入 `n`，一次执行完整个调用。若函数内部已有断点，调试器优先响应断点。

## 用观测数据理解断点

```sh
./bin/kun debug examples/recover.kun --break 42 --continue
```

第 42 行是累加观测数量的语句 `total = total + n`。暂停时输入 `locals`，可见第一行的 `name = "信天翁"`、`n = 3` 和尚未更新的 `total = 0`。输入 `n` 再输入 `p total`，总数已变为 3。此时已经离开 `Seen(n)` 匹配分支，分支变量 `n` 不再可见。

输入 `c` 后，绿头鸭数据中的问号触发错误分支，程序输出跳过原因。下一次停下时，`name` 为游隼，`n` 为 5。输入 `d all` 和 `c` 可运行至结束。

## 命令速查

| 命令 | 作用 |
|---|---|
| `b 42`、`b examples/modules/arithmetic.kun:4` | 在入口文件或指定文件设置断点。行号从 1 开始 |
| `b`、`d 42`、`d all` | 查看断点、删除指定断点、删除全部断点 |
| `c`、`s`、`n`、`finish` | 继续、进入调用、跨过调用、运行到调用者的下一处语句 |
| `bt`、`frame 1`、`frame 0` | 显示调用栈、查看调用者、回到当前栈帧 |
| `list`、`locals`、`p name` | 查看周围源码、参数和已写入的局部变量、查看一个名字 |
| `h`、`q` | 查看帮助或结束调试 |

启动时可重复使用 `-b` 或 `--break`。指定 `-c` 或 `--continue` 会直接运行到第一个断点或结束。使用 `--checked` 启用无符号溢出检查。多文件项目使用入口文件启动，断点路径相对于调试器的当前工作目录。

```sh
./bin/kun debug examples/modules/main.kun -b examples/modules/arithmetic.kun:4 -c
printf 's\nbt\nlocals\nfinish\np answer\nc\n' | ./bin/kun debug examples/add.kun
```

终端的标准输入用于接收调试命令，程序自身默认读到 EOF。需要输入数据时使用 `--stdin 文件名`。程序输出仍写到标准输出，调试器提示写到标准错误，适合脚本比对。程序自然结束时保留退出码。输入 `q` 或命令流结束会终止仍在暂停的程序。

程序参数放在调试选项之后的两个短横线后面。例如 kun debug hello.kun --continue -- 游隼。VS Code 里使用 args 字符串数组。调试模式禁止创建子进程，task.fork() 会返回 -95，需要多进程的程序请用 kun run 运行。

## 编辑器和 DAP

在装有 Kun 扩展的 Linux 或 WSL 窗口中打开发行包目录，在 `examples/add.kun` 第 7 行设置断点后启动调试。可以使用单步进入、单步跳过、单步跳出、调用堆栈、局部变量和监视窗口。监视和调试控制台支持查看局部变量名，不执行表达式。固定入口时可在 `.vscode/launch.json` 中使用以下配置。

```json
{
  "version": "0.2.0",
  "configurations": [
    {
      "name": "调试观测统计",
      "type": "kun",
      "request": "launch",
      "program": "${workspaceFolder}/examples/recover.kun",
      "cwd": "${workspaceFolder}",
      "stopOnEntry": true
    }
  ]
}
```

其他支持 Debug Adapter Protocol 的编辑器可通过标准输入输出启动 `bin/kun debug --dap`。使用原生 Linux 路径。启动参数包含 `program`，可选 `cwd`、`stopOnEntry`、`checked`、`stdin`。客户端在 `launch` 后接收 `initialized`，发送 `setBreakpoints` 和 `configurationDone`，随后才运行程序。调试时可更新断点或请求在下一条可定位语句前暂停。

## 原理与边界

- 使用同一套 Kun 和 Chicken 编译器。通过编译器输出的源码坐标、类型化 HCL 和已链接的 CHV1 指令，为临时字节码插入停点，重新计算跳转地址。原始源码、种子与正常编译产物保持不变。由随包的 `seed/egg-system --debug` 虚拟机执行程序，调试器通过单独的本地套接字读取真实栈帧。运行中的文件写入等操作会产生实际效果，请只调试可信程序。
- 每个函数实例的同一源码行只保留首个可定位语句。建议一行写一条语句。空行、注释、单独的花括号、函数签名和部分编译器生成的代码没有停点。内置标准库和自动生成的容器辅助函数被跳过。普通模块与泛型函数实例可单步进入。
- 先执行再观察赋值结果。数字、布尔、字符串、数组、结构体、Option 和 Result 可预览，列表与映射展示长度。长字符串最多预览 128 字节，数组和结构体最多预览八项。嵌套对象、部分枚举和无法推断的值可能显示地址、内部类型名或原始数值。仅支持查看，不可编辑变量。
- 当前支持按行暂停、单线程、无条件断点和源码启动。暂停请求在下一个可定位语句生效。运行至错误会保留程序诊断和退出码。暂不提供运行中进程附加、原生 ELF 调试、异常断点、条件断点或逆向单步。探针会增加执行时间和临时字节码大小，仍受 262144 条指令等虚拟机容量约束。

在发行包根目录运行 `sh tests/debug17.sh` 即可复查终端调试和 DAP 协议测试。
