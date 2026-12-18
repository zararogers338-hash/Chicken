# 坤语言实现的 Feed 优化器

[优化器源码](../src/kun-feed-opt.kun)使用基础 Kun 语法，可以由 kun-front-core 直接编译。独立程序从标准输入读取符号化 Feed，写到标准输出。它本身不调用 Python、其他优化器或汇编器。开启追踪只会向标准错误写统计，内容不会混进编译输出。

~~~sh
KUN_PASS_TRACE=1 bin/kun build --bootstrap examples/add.kun ./addition
./addition
~~~

可以把各阶段拆开，保留中间文本供核对。以下命令在安装根目录运行。

~~~sh
bin/kun-front-core <examples/add.kun >first.chh
bin/kun-high <first.chh >first.feed
cat first.feed view/aviary.feed >core.feed
KUN_PASS_TRACE=1 bin/kun-feed-opt <core.feed >small.feed
bin/kun-feed25 <small.feed >addition.cvm
seed/egg-system addition.cvm
~~~

## 保留哪些行为

- 先解析指令、整数操作数及标签，标签使用完整名称比较。指令保留原始字节区间，重写时只替换操作码和操作数，原来的标签、注释、换行和源位置标记仍在。折叠后的字面量使用原操作符的位置。最终地址由汇编器重新计算。
- 局部等价变换在标签、控制转移和源行变化处停止。只折叠两个非负 32 位字面量能够直接表示的整数结果。乘法先检查上界，除法与取余不提前执行零除，负数中间值、宽结果、受检错误和浮点求值继续由原指令处理。去掉右侧加零、乘一等恒等操作时保留左侧的求值。
- 同一基本块内，紧邻的同址读取可改为复制已读栈值。帧基址和偏移均相同的重复读取保留第一次访存。紧邻的常量写入与读取可以转发字面量，但写入仍执行。仅在检查完整的根栈复位辅助函数后，才允许合并紧邻复位或穿过复位判断常量分支。
- 对入口可达性使用显式工作栈。条件跳转同时跟随目标和顺序边，函数调用同时保留被调函数和返回后的指令。保留跳转之后供链接器读取的堆编号与类型签名。带外部符号或胶带循环的单元不会执行普通的可达性裁剪。

## 统计与边界

before 和 after 统计 Feed 指令条数，不含标签、注释或汇编器追加的 HALT。folded、identity、redundant、branches、direct 是各类变换的次数，unreachable 是删除的不可达指令数。变换次数不能直接相加推算最终条数。

在开发副本中，优化器处理自己的 19,473 条输入后保留 17,682 条。优化器、CHN3 后端、模块绑定器和 IR 工具均经过无 Python 搜索路径的自举验证。新生成的优化器对这些输入产生的输出与第一阶段逐字节一致。

该通道用于高层生成的 Feed。未识别的指令或未解析的内部目标会把原文转交汇编器诊断。输入上限为 8 MiB、1,048,576 个换行。超过时返回 75，读写失败返回 74。最终程序还受 CHV1 指令与符号容量限制。

## 复查

~~~sh
python3 -I -B tests/feedopt300.py
~~~

[专项测试](../tests/feedopt300.py)中的 Python 仅驱动测试。子进程的 PATH 排除 Python。测试核对 300 组控制流、8 条算术和访存错误路径、元数据、输入副作用、同名伪造辅助函数、两种汇编器以及受检和非受检程序的完整输出与错误位置。
