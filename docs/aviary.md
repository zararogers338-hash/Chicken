# 四类对象、鸡指针与肯德基

stdlib/aviary.ch 是纯四图符实现。可读链接入口目前是将程序的可读视图与 view/aviary.feed 交给 chicken-feed 一起解析：

    cat view/aviary-tests.feed view/aviary.feed | ./bin/chicken-feed > coop-app.ch
    ./bin/chickenc < coop-app.ch > coop-app.cvm
    ./seed/egg coop-app.cvm

前面的主程序应 HALT，以免落进库函数。纯鸡 .ch 的标签是文件内数字，因此 **不可直接拼接两份独立生成的 .ch**。低层库使用 100..160 和 1024..53264。0.13 新增的 av_collect_kfc 读取普通堆标记器维护的补充表，供 HCL 调用。HCL 同时使用低地址作为运行时状态，手写程序请勿混用这两种内存约定。

## ABI

值栈从左到右列出；调用参数最后一项在栈顶。

- av_new(role) → handle：公鸡 1、母鸡 2、篮球 4 可以显式创建；小鸡 3 必须孵化。
- av_role(handle) → role；av_alive(handle) → 0/1。无效、过期或空句柄查角色为 0。
- av_trait_set(handle,key,value) → success；av_trait_get(handle,key) → value,present。键 0..15，值为 u64，可表示零。
- av_hatch(mother,father_or_0,basketball_or_0) → handle。逐项快照继承，未冲突自动继承；两侧同值继承共同值。篮球的同键裁决 1 选父、2 选母、3 做 u64 模加合并。所有冲突先计算；任一无解不分配。av_conflicts() 返回上次缺失/无效裁决键的位图，av_hatch_error() 返回 0 成功、1 母方无效、2 父方无效、3 篮球无效、4 有冲突未裁决、5 无空槽。
- av_grow(chick,role) → success。只可小鸡转公鸡/母鸡一次；两个指针仍指向同一个对象，性状不丢。
- av_edge(handle,index,weak,target_or_0) → success。边编号 0..3，weak=0 强、1 弱；av_edge_get(handle,index) 返回引用的句柄，过期返回 0。
- av_root(index,handle_or_0) → success。根位置 0..63，显式登记。av_collect() → reclaimed；av_live() → live。KFC 标记根及可达强边，清扫未标记对象，包括互相强引用但无根的环。弱边不保活。
- 句柄 = generation × 2048 + slot。槽位 1..1024；重用时保留已递增的代次，到 u32 最大代次退役。失效句柄不能修改新对象。对象库为显式根、显式收集，无自动扫描任意 VM 栈值、并发安全或透明语言级 GC。属性是复制的数值快照；家谱与可捕获闭包的方法留待高层类型和模块加入。

测试在 VM、原生和 Chicken 自解释器都覆盖：单/双亲、错误身份、部分仲裁拒绝与冲突位图、身份别名、弱引用、复用代次、保留可达环、回收不可达环、亲本回收后仍保留继承属性。

0.4 的高级 Chicken 适配器增加 av_collect_frames(frame_pointer)。这仍由 (kfc) 显式触发，但一次收集会自动扫描所有活动高级帧中已标出的 letch 和 ch 参数；核心程序仍可以手动使用 av_root。普通整数、未登记的表达式临时值不当作对象。

## 0.13 HCL 集成

`av_collect_kfc(frame)` 在普通堆标记结束后加入临时根和从可达容器发现的鸡句柄，再追踪调用帧、显式根和强边。低层 `av_collect` 与 `av_collect_frames` 不读取补充根表。高级程序可直接使用自动回收和 `(kfc)`。详见[内存管理手册](kfc.md)。
