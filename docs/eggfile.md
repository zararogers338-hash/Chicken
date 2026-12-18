# Egg 0.18 项目清单与任务

Eggfile 用来声明 Kun 和 Chicken 项目的包、依赖与常用任务。从 0.16 起，它随 Egg 一同发行。命令行工具 `egg` 默认创建 `Egg.toml`，指定 `--eggfile` 时创建支持命名任务的 `Eggfile`。

## 第一次使用

在 Linux x86-64 或 WSL2 Ubuntu 中进入发行包目录。运行 `./demo-eggfile.sh` 可在临时目录试用两个项目。脚本不会修改用户默认仓库。也可以自己创建一个项目。

```sh
export PATH="$PWD/bin:$PATH"
egg doctor
egg new --eggfile hello
cd hello
egg plan
egg do ci
egg run
```

`egg doctor` 用一份临时清单验证语法分析和任务解析，不运行项目中的任务，也不安装依赖。看到 `Eggfile parser: OK` 表示这项检查通过。若提示缺少 `bin/egg-parse`，可在工具链根目录运行 `sh build-eggfile.sh` 重建解析器。

模板创建 `src/main.kun`、`tests/smoke.kun` 和以下 Eggfile。

```text
app "hello" {
    version "0.1.0"
    task ci { check test build }
}
```

`egg plan` 只读清单，列出声明的版本、依赖约束和任务步骤，不创建项目缓存、不安装、不执行任务。`egg do ci` 按顺序执行三个步骤，任一步失败就停止，报告失败的任务名与步骤，并保留该步骤的退出码。项目的编译结果在 `.egg/build/hello`。在已有锁文件的项目中，`egg do ci --locked` 把锁定模式传给每一步。

## 用一个本地库

在两个项目的共同父目录下建库和应用。

```sh
egg new --eggfile --lib calc
egg new --eggfile demo
cd demo
egg add ../calc
```

库模板公开了 double。此时 demo 的清单包含 `use "calc" from "../calc"`。将 demo/src/main.kun 改为以下内容即可调用。

```text
import calc

fn identity<T>(value: T) -> T { return value }

fn main() {
    let input: int = identity<int>(21)
    println(calc.double(input))
}
```

运行 `egg run` 得到 42。修改路径库后用 `egg update` 刷新已锁定的快照。路径依赖仅供本地开发，打包前请替换为已经发布的版本。

## 从仓库引用

```text
app "birdwatch" {
    use "flock-stats" "^1.0.0"
    task ci { check test build }
    task start { run }
}
```

应用的默认版本是 0.1.0。示例对应 [birdwatch](../examples/eggfile/birdwatch/Eggfile) 和 [flock-stats](../examples/eggfile/flock-stats/Eggfile)。在 .kun 源码里短横线写成下划线，例如 `import flock_stats as stats`。用 `egg install` 解析版本，用 `egg do start` 运行。仓库结构、发布、校验与冲突处理见 [Egg 包管理器](egg.md)。

## 语法和执行范围

| 声明 | 用法 |
|---|---|
| `app "name" { ... }` | 应用，入口 src/main.kun |
| `lib "name" { ... }` | 库，入口 src/lib.kun |
| `version "1.2.3"` | 可省略。只接受三段式稳定版本 |
| `use "name"` | 任意兼容版本，等同于星号 |
| `use "name" "~1.2.3"` | 也接受精确版本、=、^ 和星号，规则见[锁文件说明](egg-lock.md) |
| `use "name" from "../name"` | 从本地目录取库，允许空格和中文路径 |
| `task ci { check test build }` | 定义一个命名任务。可用步骤为 install、check、test、build、run。库不能使用 run |

一个文件只能声明一个项目。分号可选，支持 #、// 和块注释。字符串用双引号，暂不支持转义。文件最长 128 KiB，每个引号内最多 256 字节，最多 128 个直接依赖、64 个任务，每个任务 1 至 32 个步骤。语法错误报告行和 UTF-8 字节列。任务没有嵌套、任意命令、表达式求值或安装钩子。test 与 run 会执行当前项目的代码，请仅对自己信任的项目显式运行。

## 与 Egg.toml 和已有软件包兼容

- 使用 Eggfile 时无需同时维护 Egg.toml。两个清单共存会报告错误。原来的 Egg.toml 项目仍可直接使用。未指定 --eggfile 时，新项目继续使用 Egg.toml。
- `egg export` 将等价的 Egg.toml 输出到标准输出，不写入项目。需要保存时请选择其他路径，例如 `egg export > ../manifest.toml`。不要直接重定向到同一目录的 Egg.toml。
- `egg add` 和 `egg remove` 会更新当前清单，并在依赖解析失败时回滚。编辑只针对相关依赖的声明区间，外部注释、任务和其他声明保留。
- `egg pack` 和本地发布会把包元数据规范化为 Egg.toml，继续使用 EGG1。任务不会写入包元数据，安装不会运行库作者的任务。只调整任务不会改变库归档的摘要。
- 词法与语法分析使用 Chicken 自身的高级语言实现，复用 Kun 的词法分析器，编译为原生的 bin/egg-parse。依赖求解、文件管理和任务调度仍由 Bash 和 Linux 工具负责。

## 源码和验证

[Egg 语法分析器](../src/eggfile.chh) 与 [规范四图符源码](../src/eggfile.chh4) 随包提供。修改源码后运行 `sh build-eggfile.sh --refresh`。不带选项构建会先确认两种源码一致。运行 `bash tests/eggfile.sh` 和 `bash tests/eggfile-cases.sh` 可复核新增行为。
