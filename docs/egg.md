# Egg 0.29.0-preview.13 包管理器

0.29 预览版提供 [B-29 原生编译](b29.md)与 [Egg 项目支持](b29-egg.md)。

0.27.1 改进[普通程序的原生性能](native271.md)，附带与 JavaScript 的对照测试（历史归档）。

0.27 新增[连续数组与矩阵](num.md)、[SIMD 与多核](kernels27.md)和[数据表](table.md)。

0.26 新增[流式数据集](dataset.md)、[嵌套字段读取](json26.md)和[单文件启动器](launch26.md)。

0.25 更新见[字典](maps25.md)、[JSON 原生路径](json25.md)和[首次编译](compile25.md)。

0.24 新增[寄存器后端](native24.md)和[编译缓存](cache.md)。此前更新见[对象与抽象](abstractions.md)、[协程与事件循环](async.md)、[中间表示与优化](optimizer.md)、[C 外部函数接口](ffi.md)。扩展语法的编译步骤需要 Python 3.10 以上版本。

0.18 允许在 egg run 的双短横线分隔符后传递程序参数。例如 egg run --locked -- 游隼。程序用 os.arg(0) 读取鸟名，详见[命令行参数](os.md)。

本版另可用 [Eggfile](eggfile.md) 声明项目和任务。下文中的 Egg.toml 用法仍适用。

Egg 管理项目、源码包和依赖。Kun 负责语言语法和函数绑定，Chicken 负责类型检查、目标文件、链接与执行。包管理命令使用 Bash 和 Linux 系统工具，编译和日常安装都不依赖 Python、Node.js 或 C 编译器。

## 运行随包示例

进入发行包根目录。以下两条命令不会修改当前用户的默认仓库。

```sh
./bin/egg doctor
./demo-egg.sh
```

演示脚本在临时目录中复制两个项目，检查并打包 [flock-stats](../examples/eggs/flock-stats/src/lib.kun)，核对生成的包与 [发行包中的 .egg](../examples/eggs/flock-stats-1.0.0.egg) 逐字节一致，发布到临时仓库，再在 [birdwatch](../examples/eggs/birdwatch/src/main.kun) 中按锁文件安装、运行测试和构建。原生程序、字节码和看不到仓库的离线运行都应输出 `每次观测的平均只数 = 12.0`。

## 从零开始共享一个库

在发行包目录执行。以下例子把两个新工程和演示仓库放在新建的工作目录中。

```sh
export PATH="$PWD/bin:$PATH"
mkdir kun-work
cd kun-work
export EGG_REGISTRY="$PWD/registry"

egg new --lib calc
cd calc
egg test
egg pack
egg publish
cd ..

egg new demo
cd demo
egg add 'calc@^0.1.0'
```

将刚刚创建的 demo/src/main.kun 改为以下内容。库模板已经提供了公开函数 double。

```text
import calc

fn main() {
    println(calc.double(21))
}
```

在 demo 中执行以下命令，输出应为 42。

```sh
egg tree
egg check --locked
egg run --locked
egg build --locked --verbose
./.egg/build/demo
```

把 `Egg.toml` 和 `Egg.lock` 一同保存进项目版本库。另一个人只需要有同一份依赖包，在项目中执行 `egg install --locked` 即可复建。若要随项目转交包文件，可用 `egg publish /path/to/calc-0.1.0.egg` 将它放进接收端的本地仓库，再执行锁定安装。

## 命令速查

| 命令 | 行为 |
|---|---|
| `egg new DIR` | 创建带 src/main.kun、tests/smoke.kun、Egg.toml 和 .gitignore 的应用 |
| `egg new --lib DIR` | 创建以 src/lib.kun 为接口的库。可通过 --name 指定包名 |
| `egg init`、`egg init --lib` | 在已有目录创建清单，保留已存在的入口文件 |
| `egg add name`、`egg add 'name@^1.2.0'` | 从本地仓库选择符合约束的稳定版本，更新清单、锁文件和安装副本。无约束等价于星号 |
| `egg add ../lib`、`egg add --path DIR` | 安装开发中的本地库，路径写入清单并对源码取快照 |
| `egg add FILE.egg` | 将本地归档放入仓库并作为精确版本加入依赖 |
| `egg remove name` | 删除直接依赖并重新解析剩余依赖 |
| `egg install`、`egg lock` | 解析、校验和安装依赖。已有可用锁文件时遵循锁定结果 |
| `egg install --locked` | 要求依赖约束、来源、版本与摘要符合已有锁文件 |
| `egg update` | 重新选择全图的兼容版本，刷新改动过的本地路径库 |
| `egg list`、`egg tree` | 查看解析版本及摘要，或按包列出依赖边 |
| `egg check` | 检查可达的源码、类型和链接关系，不执行应用 |
| `egg build` | 为应用生成 .egg/build/包名，为库生成 .egg/build/包名.cho |
| `egg build --cvm` | 为应用生成完整链接的 .egg/build/包名.cvm，可交由 kun run 执行 |
| `egg run` | 在项目根目录运行应用程序 |
| `egg test` | 先检查入口，再按顺序运行当前项目 tests/ 下的 .kun 文件。每个文件都有自己的 main，非零退出视为失败 |
| `egg pack [OUT.egg]` | 创建确定性源码包。默认输出为 dist/包名-版本.egg；不会覆盖同名文件 |
| `egg unpack FILE.egg NEW_DIR` | 校验归档并解包到新目录 |
| `egg publish [DIR 或 FILE.egg]` | 将库发布到本地目录仓库。相同版本和相同内容可重复发布，不同内容会被拒绝 |

运行、构建和测试可加 --locked。--checked 打开 uint 算术保护。--verbose 会显示哪些模块重新编译、哪些复用了缓存。项目测试只运行自己的代码；依赖安装和解包过程不会执行包中的脚本或测试。测试内容由项目作者决定，请在信任源码后再运行应用或测试。

## Preview 4 的并发与增量构建

- `egg run` 在项目锁内解析依赖、编译到私有字节码文件并保留源码位置及副本。启动应用前立即释放项目锁并关闭锁描述符。程序等待输入或长时间提供服务时，同一项目可以继续 `egg check`、`egg build`。再次构建不改变已启动程序，错误摘录保留启动时的源码。
- `egg test` 在同一次锁定期间编译本轮全部测试，然后解锁，按文件名顺序逐个运行，遇到失败停止。若测试有编译错误，在启动首个测试前就会报告。测试中途改动的源码留到下轮生效。快照存在本次命令的临时目录，命令结束后清理。程序自行读写的普通文件仍然可以变化。
- 调换相同模块的导入顺序时，依赖库继续复用 CHO1。项目内模块共用同一次包清单解析。用 `egg build --verbose` 查看对象复用情况，使用 `--opt-stats` 会强制重编以收集统计。链接前仍会核对接口、源码位置信息及对象摘要。
- [并发与缓存测试](../tests/egg294.py)检查应用和测试运行时并行构建、诊断摘录、输入与退出码，并用 20 个库核对调换导入顺序时只重编入口。可在发行包根目录运行 `python3 -I -B tests/egg294.py`。

## 仓库和离线使用

仓库优先使用 `egg --registry DIR 命令` 指定的目录，其次是 EGG_REGISTRY、EGG_HOME 下的 registry，默认值为 `$HOME/.local/share/egg/registry`。按 `包名/版本.egg` 保存。仓库不可用时，已按锁安装并通过内容校验的仓库依赖可以离线使用。路径依赖需要原目录存在。准备发布库时先将路径依赖改为仓库版本。版本范围、冲突回退及失败恢复见[锁文件手册](egg-lock.md)。

可用 `egg fetch URL --sha256 HEX` 将一个明确指定的 HTTPS 归档取到本地仓库，或用 `egg add URL --sha256 HEX` 同时固定为项目依赖。HEX 是从可信渠道获取的整个文件的 64 位十六进制 SHA-256 摘要。此功能需 curl，回归使用离线模拟传输。没有默认公网索引，也不会向外部服务器上传源码。归档中若有传递依赖，须事先在本地仓库准备好对应包。

## 构建目录和包格式

- 源文件放在 src/，测试文件放在 tests/。应用以 main.kun 为入口，库以 lib.kun 为公开入口。使用 `import local.parts` 访问包内 src/parts.kun。使用声明过的包名访问其他库，短横线在 import 时写作下划线。详见[模块手册](modules.md)。
- .egg/deps 保存已校验的依赖快照，.egg/cache 存放按输入内容寻址的 CHO1，.egg/build 存放最终产物及 objects.tsv。Egg 在构建时更新这些生成文件，请勿把自己的源文件放入其中。使用 flock 串行处理同一项目的包管理操作。
- .egg 后缀的 EGG1 是未压缩目录快照，头部包含正文 SHA-256。正文采用排序后的路径和长度记录。包中只纳入 Egg.toml、src/ 和 tests/ 下的 .kun、可选 README.md 与 LICENSE。Egg.lock、缓存、构建产物及隐藏配置文件不随包发布。摘要能检测字节变化，不能证明作者身份。
- 每个包最多 512 个文本文件、8 MiB 内容，单个 .kun 最多 128 KiB，其他文件至多 1 MiB。源路径分量采用小写 Kun 标识符，每段不超过 24 字节，内部路径最长 240 字节。归档拒绝符号链接、绝对路径、重复条目及越界路径。
- 适用 Linux x86-64 或 WSL2 Ubuntu。使用 Bash 5、GNU coreutils、find、awk、grep、sed、cmp、flock、iconv 等系统工具。脚本 bin/egg 与底层虚拟机 seed/egg 分工不同，项目管理使用前者。
