# HCL：高级 Chicken

0.16 的 Kun 泛型会展开成带类型的 HCL 代码。生成的内部变体表达式 `(vnew 类型 分支编号 可选载荷)` 由高级编译器验证并使用 KFC 分配。一般用户请使用[坤语言的构造器和模式匹配](generics.md)。

这是 Chicken 自己写的前端，不是 Lisp 或 Python 的解释器。它有两种表面格式：.chh 可读视图、.chh4 规范四图符。两边进入同一个语法与语义分析器。[0.11 的源码定位和算术检查](diagnostics.md)可通过 CLI 使用。HCL 编译链不需要宿主高级语言。

    ./bin/chicken-high-encode < examples/factorial-high.chh > factorial.chh4
    ./bin/chicken-high < factorial.chh4 > factorial.feed
    ./bin/chicken-feed < factorial.feed > factorial.ch
    ./bin/chickenc < factorial.ch > factorial.cvm
    ./bin/chicken-native 3<seed/egg < factorial.cvm > factorial
    chmod +x factorial
    ./factorial

bin/chicken-build high 可编排这些阶段。若某个中间阶段返回非零，不要继续使用该临时产物。高级前端错误诊断为行、字节列。编辑视图允许 ASCII # 行注释；同一输入不能混两种格式。高层前端源码本身使用 Chicken 核心，尚未将其改写成 HCL 自己的高级写法。

## 0.14 标准库

`bin/chicken std math string` 生成可供 typed HCL 使用的前缀。新表达式 `(freeze buffer count)` 复制 bytes 中的前 count 个字节，返回独立的 string。count 的类型为 int。详见 [标准库](stdlib.md)。

## 0.13 运行时

HCL 默认启用 [KFC 2.0](kfc.md)。数组、字符串、结构体和鸡对象可自动回收。typed 模式新增 chs 和 resize。手动构建含有鸡对象、模块接口或显式 kfc 的 HCL 程序时，请在前端输出后合入 view/aviary.feed，再运行 chicken-feed。CLI 已代为完成。

## 0.12 静态类型模式

第一条声明为 `(typed)` 时，使用[基础类型手册](types.md)中的语法。原先的函数式写法、字节码结构和四图符文本仍可使用。下文的最小语法和早期章节描述未开启类型模式的行为。

## 最小语法

    (fn sum (a b)
        (return (+ a b)))

    (fn main ()
        (let values (array 2))
        (store values 0 19)
        (store values 1 23)
        (print (call sum (at values 0) (at values 1)))
        (putc 10))

- 函数是顶层 (fn 名称 (参数...) 语句...)；main 必须存在、零参数。所有函数都可前向调用，链接时检查存在性、重复定义和参数数量。函数的局部变量和参数以调用帧存放，递归不会覆盖上层 n。
- 语句：let, set, return, if, while, do, print, putc, drop, store, exit。if 明确有两支，每支是一个语句，常用 (do ...) 组合。while 也接受一个语句作为循环体。
- 表达式：无符号 32 位字面量（运算按 u64），局部变量、(+ a b)、(- a b)、(* a b)、(/ a b)、(% a b)、(= a b)、(< a b)、(call f ...)、(array n)、(at array index)、(read)。
- 局部名字按函数登记，let 不得重名。0.11 在读取前检查每条可继续执行的路径是否已经赋值。详见[诊断与迁移](diagnostics.md)。每个函数最多 63 个参数与局部槽合计；调用帧由运行时帧保护。数组是带长度的 u64 向量，store/at 按声明长度检查索引；地址不是不透明的安全引用，0.13 会自动回收不可达块。已有 UTF-8 字节串，浮点需启用 typed 模式。暂不支持异常、闭包或并发。对象与 KFC 已接入 HCL 的显式根接口，见下节。
- 多文件工程可拼接同一种源形式交给前端。一次编译里共享一个函数名空间并检查重名。分开编译和链接请见下文 0.6。示例 math-lib.chh4 和 import-main.chh4 两文件链接输出 42。

## 规范四图符

仍以公鸡、母鸡、小鸡、篮球表示四进制位 0、1、2、3。按组识别语法记号，不是把一份现成宿主语言程序逐字节翻译：

- 两位标签的值 0/1 表示列表开/闭，2 后接 16 位无符号整数，3 后接 3 位长度与每个 ASCII 名字字符 4 位（名字最长 24 字节）。4..10 分别表示 + - * / % = <。所有数据紧随本组标签，无内部空白。
- 注释、源代码的换行和缩进不参与编码；格式化器以一组一行输出。命令重复运行得到同一份规范源。四图符和可读输入在案例中生成逐字节相同的内部视图和程序。

## 0.4 鸡对象与活动帧根

表达式：
- (cock)、(hen)、(basket) 新建对象；(hatch mother father basket) 孵化，缺省父方或篮球用 0。
- (teach who key value)、(trait who key)、(has who key)、(grow who role)、(role who)、(alive who)。
- (link owner slot weak who)、(edge owner slot)、(live)、(fault)、(conf)、(freed)。
- (letch name expr) 与 let 相同，但将该局部位置登记为 Chicken 根；参数写成 ((ch hen) threshold) 即第一个参数为 Chicken 根，第二个是普通值。

(kfc) 可随时显式执行收集。0.13 还会在分配预算或空间压力触发时收集，自动识别活动局部槽、临时引用和容器中的句柄。typed 程序根据类型追踪，未标注程序采用保守扫描。低层 Aviary 规则见 [Aviary](aviary.md)。

bin/chicken-build high 自动合入 aviary 链接视图。若手动分阶段编译高级对象程序，将 chicken-high 输出与 view/aviary.feed 一同送给 chicken-feed。

## 0.5 字符串、句柄与文件

字符串字面量最多 256 字节（按 UTF-8 编码），支持 \\, \", \n, \r, \t, \0。内容在运行时成为有长度的字节数组，内含 NUL 可打印/复制，但文件路径拒绝 NUL。长度按字节而不是 Unicode 字符数。(text array) 以原始字节写 stdout。纯四图符增加值为 11 的两位标签，后跟 5 位长度，再给每个字节 4 位四进制，用语义长度而不是见零结束。

- (open path) 只读；(create path) 建立新文件，默认不覆盖既有文件。返回 fd 或全 1 的无符号值（可以判断 (+ fd 1) 是否为 0）。相对路径以程序当前目录为准。
- (getb fd) 读一字节，EOF 为全 1；(send fd byte) / (close fd) 返回 1 成功、0 失败。
- (readn fd array) 读不超过数组容量（单次最多 65536 字节），返回真实读入范围；0 是 EOF。系统读失败为全 1。(writen fd array n) 返回操作系统实际接收字节数，系统失败为全 1；短写需要调用者检查。本包的高层复制示例把短写当明确失败，而原始帧生成器实现了重试。
- 0.13 会回收不可达的缓冲区，重复使用固定缓冲区仍有助于减少分配。文件句柄用 close 显式关闭。

## 0.6 独立编译与符号接口

可读声明同样可编码成纯四图符。声明在函数定义之前：

    (extern double 17 1)
    (fn main () (print (call double 21)) (putc 10))

    # 单独文件
    (lib)
    (export twice 17)
    (fn twice (n) (return (+ n n)))

extern 给本地别名、公开数值编号和参数个数。export 给当前文件函数名及公开编号；导出签名的参数数按函数定义计算。局部函数名不需要相同。公开编号 0..127，参数数 0..63，ABI 符号号为 64 × 编号 + 参数数。缺失或参数数不匹配在链接时失败。参数种类目前仍遵循同一 u64 ABI，链接器不做静态类型比对。

用 chicken-build object-high 分别编译每份输入为 .cho，再按主程序、库的顺序串联对象并交 chicken-link。后续只需对改动的文件重建 .cho；长线可再加形式化接口文件、符号名字的稳定清单、版本化包和 ABI 检查。低级编辑视图可以直接用 LABEL @N、CALL @N，N 为 0..8191。
