# 坤语言 0.29.0-preview.13 补全、悬停与定义跳转

第三预览版的等价器可通过终端命令 [kun equiv](equiv293.md) 使用。编译器优化见[循环分析](preview3.md)。

0.29 预览版提供 [B-29 原生编译](b29.md)与 [Egg 项目支持](b29-egg.md)。

0.27.1 改进[普通程序的原生性能](native271.md)，附带与 JavaScript 的对照测试（历史归档）。

0.27 新增[连续数组与矩阵](num.md)、[SIMD 与多核](kernels27.md)和[数据表](table.md)。

0.26 新增[流式数据集](dataset.md)、[嵌套字段读取](json26.md)和[单文件启动器](launch26.md)。

0.25 更新见[字典](maps25.md)、[JSON 原生路径](json25.md)和[首次编译](compile25.md)。

0.24 新增[寄存器后端](native24.md)和[编译缓存](cache.md)。此前更新见[对象与抽象](abstractions.md)、[协程与事件循环](async.md)、[中间表示与优化](optimizer.md)、[C 外部函数接口](ffi.md)。扩展语法的编译步骤需要 Python 3.10 以上版本。

在已连接 `kun lsp` 的编辑器中打开 `.kun` 文件。输入英文句点会请求成员补全，也可使用编辑器的“触发建议”命令。VS Code 默认使用 Ctrl+Space 触发建议、F12 转到定义、Ctrl+Shift+O 显示当前文件的大纲。若输入法占用了快捷键，可从命令面板调用这些操作。

## 在观测程序里试一试

打开 [examples/recover.kun](../examples/recover.kun)。将光标放在下表指定位置，不必删掉后面的单词。补全采用前缀筛选，确认候选项时会替换光标所在的整个标识符。

| 光标位置 | 预期结果 |
|---|---|
| `import std.` 的点后 | 可选 math、random、string、collections、csv、os、fs、net、task、json、http、regex、datetime 和 db。鸡器学习库在 `import chicken.` 下 |
| `csv.try` 的 y 后 | 显示 try_read 和 try_parse。将鼠标停在 try_read 上可见返回类型 `Result<csv_table, string>` |
| `Ok(t)` 分支中 `t.` 的点后 | 显示 rows、cols、data。t 是成功分支取出的表格 |
| `totals.` 的点后 | 显示 Map 的方法，try_get 返回 `Option<int>` |
| `names.` 的点后 | 显示 List 的方法，push 接受 string |
| `Reading.` 的点后 | 显示 Seen、Invalid 和 Missing |

在 `csv.try_read` 的函数名上按 F12，会打开 [csv-result.kun](../stdlib/kun/csv-result.kun) 中的实现 `csv_try_read`。在 `totals` 上按 F12 会跳回相应的 `let`。大纲列出函数、结构体、枚举及其字段或分支。

## 多文件项目

- 识别同文件的前向声明、形参、当前函数中已写出的 `let` 和当前匹配分支的绑定名。其他函数的局部变量和其他分支的绑定名不参加补全。普通 `let` 使用坤语言的函数作用域。
- 根据 `import local.tools.ops as calc` 解析模块，输入 `calc.` 只列出该文件的 `pub fn` 和 `export fn`。已打开模块采用编辑器中的最新文本，包括尚未保存的内容。注释和字符串中的标识符不会进入索引。
- 普通项目从当前文件所在目录解析本地模块。含 Egg.toml 或 Eggfile 的项目使用项目的 src 目录。声明过的直接依赖从 `.egg/deps/包名/src/lib.kun` 读取，包名中的短横线在 import 中变为下划线。先运行 `egg install` 准备依赖。索引器只读文件，不安装依赖、不执行应用程序或项目任务。
- 随包标准库提供常用公开接口的签名和源码跳转。导入 `std.random` 也会自动带入 math。List 和 Map 属于编译器内置容器，无需导入。

## 支持范围

补全使用容错词法和声明索引。类型信息来自注解、简单初始化表达式、显式泛型实参、函数返回类型以及可辨认的匹配分支。复杂表达式、正在编辑的残缺声明、独立项目中从子目录反查入口目录等情况，候选项可能不完整。编译可行性以 `kun check` 的诊断为准。没有源码声明的内置操作可以显示签名，无法跳转到用户文件中的定义。

语言服务器使用 LSP UTF-16 位移，中文和表情符号可出现在标识符之前。编辑器端实现见 [kun_index.py](../tools/kun_index.py)。在发行包根目录运行 `python3 -B tests/index17.py` 可独立复查补全、悬停、定义位置和文档大纲。
