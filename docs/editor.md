# 在编辑器里使用坤语言 0.29.0-preview.13

第三预览版的等价器可通过终端命令 [kun equiv](equiv293.md) 使用。编译器优化见[循环分析](preview3.md)。

0.29 预览版提供 [B-29 原生编译](b29.md)与 [Egg 项目支持](b29-egg.md)。

0.27.1 改进[普通程序的原生性能](native271.md)，附带与 JavaScript 的对照测试（历史归档）。

0.27 新增[连续数组与矩阵](num.md)、[SIMD 与多核](kernels27.md)和[数据表](table.md)。

0.26 新增[流式数据集](dataset.md)、[嵌套字段读取](json26.md)和[单文件启动器](launch26.md)。

0.25 更新见[字典](maps25.md)、[JSON 原生路径](json25.md)和[首次编译](compile25.md)。

0.24 新增[寄存器后端](native24.md)和[编译缓存](cache.md)。此前更新见[对象与抽象](abstractions.md)、[协程与事件循环](async.md)、[中间表示与优化](optimizer.md)、[C 外部函数接口](ffi.md)。扩展语法的编译步骤需要 Python 3.10 以上版本。

B-29 预览扩展包含匹配的系统运行时和单文件编译缓存。要使用寄存器后端，请在终端执行 `kun build -O`。运行和调试按钮继续使用虚拟机。应用运行库和本地 API 示例见[应用开发入门](applications.md)。单进程调试支持在 launch.json 的 args 中传入字符串数组。多进程示例请使用运行按钮，详见[系统编程入门](system.md)。

## 在 VS Code 中试一次完整的开发流程

1. 在扩展面板右上角选择“从 VSIX 安装”，选择 kun-chicken-0.29.0-preview.13.vsix（历史归档）。也可在发行包根目录运行下方命令。安装包包含匹配版本的编译器、语言服务和调试适配器，无需 npm 或 pip。
2. 打开 [Kun.code-workspace](../Kun.code-workspace)。确认这是你信任的本地项目后启用工作区功能。在受限模式下扩展不会运行。开发普通项目时直接打开项目目录也可以。
3. 打开 [examples/add.kun](../examples/add.kun)。把光标放到第 6 行的 `add` 上看签名，按 F12 跳到定义。用 Alt+左方向键返回。打开命令面板中的“转到编辑器中的符号”可列出两个函数。
4. 把第 7 行的 `answer` 改为 `answr`。稍等片刻，问题面板出现 E0101。输入 `ans` 后按 Ctrl+Space，选择 `answer`。诊断会在下一轮编译后消失。若系统输入法拦截快捷键，从命令面板选择“触发建议”。
5. 去掉第 6 行的空格，执行“格式化文档”。保存后点击右上角的运行按钮，在“输出 → Kun · 坤语言”里查看 42。点停止按钮可以结束运行中的程序。
6. 在第 7 行行号左边单击设置断点。选择“运行和调试 → Kun · 加法与单步”，按 F5。第 6 行暂停时按 F11，检查参数 `a = 20` 和 `b = 22`。按 Shift+F11 返回调用者，停在第 7 行，局部变量 `answer` 应为 42。再次按 F5，程序输出 42 后结束。

```sh
code --install-extension ./editors/kun-chicken-0.29.0-preview.13.vsix
code ./Kun.code-workspace
```

另一个练习是打开 [examples/recover.kun](../examples/recover.kun)，在第 42 行设置断点。选择“Kun · 观测数据与断点”后按 F5，观察 `n`、`name` 和 `total`。第一次会读到 3，第二次会读到 5，中间的无效值会走错误分支。操作过程见[调试手册](debugger.md)。

## 环境与配置

- 执行环境为 Linux x86-64，编辑工具依赖 Python 3.10 以上版本、Bash 和常用 Linux 工具。Windows 本机 VS Code 通过系统的 WSL2 启动，已在 Ubuntu 24.04 验证。普通命令行程序不需要 SDL2。编译和运行代码仍使用 Chicken 工具链。
- Windows 直接打开本地盘符目录，例如 C 盘的项目，扩展按 WSL 的标准挂载位置 `/mnt/c` 转换。若使用 Linux 主目录、网络共享路径或自定义挂载位置，请在 WSL 窗口中打开 Linux 项目并将 VSIX 安装到该窗口。
- `kun.wslDistribution` 默认使用当前 WSL 发行版。可在用户设置填入 Ubuntu-24.04 等已安装的名称。`kun.executablePath` 可覆盖内置工具链，指向 0.19 的 `bin/kun`，Windows 使用盘符绝对路径。这两项仅从本机设置读取。修改后重新加载窗口。
- `kun.liveDiagnostics` 默认开启。使用保存时格式化可在用户的 `[kun]` 设置内启用 `editor.formatOnSave`。格式化输出和终端中的 `kun fmt` 相同。扩展没有默认开启保存时改动源码。
- 手动检查、运行和调试使用磁盘上的代码。右上角按钮启动前会保存当前文件。若改过其他模块请先“全部保存”。运行目录为操作文件所在的工作区文件夹，单独打开一个文件时为其所在目录。调试时通过配置的 `cwd` 覆盖，`stdin` 可以指定输入文件。输出面板没有交互输入，交互程序可在终端用 `kun run` 启动。

## 覆盖范围

| 文件 | 编辑支持 |
|---|---|
| .kun | 高亮、括号、注释、片段、补全、悬停、定义跳转、大纲、编译诊断、格式化、检查、运行、源码调试 |
| Eggfile | 清单和任务关键字、字符串与注释高亮 |
| .chh、.feed | HCL 和 Feed 的基础高亮与注释 |
| .ch、.chh4 | 四种核心图符分别高亮 |

输入 `main`、`fn`、`matchres`、`matchopt` 或 `while` 后选择对应片段。若用户设置禁用了片段，可在命令面板里执行“插入代码片段”。[补全说明](completion.md)介绍标准库、List、Map、枚举以及已安装依赖的支持范围。补全使用容错索引，复杂表达式的推断可能不完整。类型错误以编译器结果为准。

实时诊断对当前内容和引用模块建立临时副本，调用同版本的 `kun check`。它不会执行程序、运行 Egg 任务或联网安装依赖。打开包含依赖的项目时，需要先在可信环境执行 `egg install`。引用的已打开模块采用未保存内容。编译器通常在首个错误处停止；若错误来自其他文件，消息包含对应路径和坐标。编辑器显示 UTF-16 列，终端诊断显示 UTF-8 字节列。

## 其他编辑器和命令行

| 命令 | 用途 |
|---|---|
| `bin/kun lsp --stdio` | 语言服务器，stdio、Content-Length、JSON-RPC、UTF-16 坐标。接受全文或增量更新 |
| `bin/kun debug --dap` | DAP 调试适配器，使用 Linux 绝对路径启动 .kun 程序 |
| `bin/kun debug examples/add.kun` | 终端中单步执行、查看栈帧与局部变量 |
| `bin/kun fmt examples/add.kun` | 标准输出预览可读源码。使用 `--write` 写回，`--check` 可接入 CI |
| `bin/kun format examples/add.kun` | 沿用旧版的四图符编码输出 |

其他 LSP 客户端将文件类型设为 kun，命令指向发行版的 bin/kun，参数为 lsp、--stdio。支持 file URI、didOpen、didChange、didSave、didClose、completion、hover、definition、documentSymbol、formatting 和 publishDiagnostics。将初始化选项 diagnostics 设为 false 可关闭自动检查。当前不提供重命名、全项目引用搜索或自动修复。

## 验证和重新打包

在 Linux 发行包根目录执行 `./tests/test.sh`，包含离线 VSIX 文件一致性检查和真实 LSP、DAP 通信测试。单独重建扩展可运行 `python3 -I -B editors/build_vsix.py /tmp/kun-test.vsix`，输出路径需要尚不存在。VS Code 的独立集成测试脚本是 [tests/vscode17.js](../tests/vscode17.js)，仅用于临时测试工作区。详见[本次验证记录](verification.txt)。
