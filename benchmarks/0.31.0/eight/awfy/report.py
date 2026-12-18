from measure import spec
from pathlib import Path
import json,statistics
notes={
 'Bounce':('adapted','100 球 × 50 步','保留 16 位随机序列和碰撞规则，采用四个平行数组。'),
 'CD':('adapted','100 架 × 200 帧','同轨迹、体素和逐格碰撞计数。以定长稀疏桶替代红黑树，化简共同的 x 和 z，枚举初始格周围 3×3 格。'),
 'DeltaBlue':('adapted','n=100','约束图用整数编号，按优先级增删和传播。链式 100 次，四次投影各 10 次。'),
 'Havlak':('adapted','n=1，5213 节点，51 次大图识别','显式 DFS、前驱分类和并查集，保留循环嵌套森林，用数组和时间戳替代对象及哈希集合。'),
 'Json':('adapted','RAP 25820 B，156 项','上游 JS 手写解析器与 Kun std.json（允许自带原生实现），非纯语言解析器对比。'),
 'List':('adapted','链长 15/10/6','以整数编号表示 next 链接，保留递归和逐节点比较。'),
 'Mandelbrot':('full','220×220，50 次上限','逐点迭代，字节累加，保留上游更新顺序。'),
 'NBody':('adapted','5 体 × 1000 步','5 体位模式初值。Kun 用 std.math.sqrt，V8 核验原始能量，再对照能量乘 10⁹ 的截断值。'),
 'Permute':('full','7 个元素','核对排列校验和 720 及递归次数 8660。'),
 'Queens':('full','8 皇后 × 10','校验 1130 次试探和解校验和 20884。'),
 'Richards':('adapted','10000 次空闲任务','6 任务、8 包，数组记录任务状态和包链，检查入队 23246 次和挂起 9297 次。'),
 'Sieve':('full','上界 5000','相同初值、筛选顺序、素数计数。'),
 'Storage':('adapted','4 叉深度 7，5461 次分配','每个节点分配数组，子节点以长度代替引用，提前失去可达性，不能直接用于 GC 优劣结论。'),
 'Towers':('adapted','13 层，8191 次移动','按盘号链接，保留三座塔和非法移动检查。')
}
out=[]
for name,n,reps,expected in sorted(spec):
    row={'name':name,'scale':notes[name][1],'kind':notes[name][0]}
    for engine in ['kun','v8','c']:
        f=Path('raw')/f'{name}.{engine}.json'
        ms=None
        if f.is_file():
            d=json.loads(f.read_text())
            assert d['batch']==reps and d['size']==n and d['expected']==expected
            assert len(d['ns_and_output'])==11 and all(x[1]==reps*expected for x in d['ns_and_output'])
            ms=statistics.median(x[0] for x in d['ns_and_output'][4:])/(1_000_000*reps)
            assert ms==d['median_ms']
        row[engine+'_ms']=ms
    assert all(row[e+'_ms'] for e in ['kun','v8','c'])
    row.update(verified=True,note=notes[name][2])
    out.append(row)
Path('results.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
print('checked',sum(r['verified'] for r in out),'C comparisons',sum(r['c_ms'] is not None for r in out))

intro="""# Are We Fast Yet? · B-29 0.31.0

本次测了 AWFY 全部 14 个程序，每项选一个工作规模，覆盖 9 个微基准和 5 个宏基准。14 个坤程序均经 `kun build --b29` 生成独立可执行文件。14 项均有单独编译的 C 对照。另以 46 个程序与规模组合复核输出。数据不代表 AWFY 的全套参数扫描或官方成绩。

## 数据来源和比对范围

上游为 [smarr/are-we-fast-yet](https://github.com/smarr/are-we-fast-yet)，工作负载取自 [JavaScript 目录](https://github.com/smarr/are-we-fast-yet/tree/master/benchmarks/JavaScript)。本地实验日期为 2026-12-18。本轮保留原始输入和各语言源程序。在 0.31.0 编译器冻结后，重新构建所有坤与 C 程序，并重新运行三种引擎。此前试跑的样本未计入本次中位数。GitHub 归档连接失败后，逐文件读取 master 及 refs/heads/master 的公开 raw 源码页面，按行号还原文本，检查行数、Node 语法和上游自检。16 个模块均按 SHA-256 对齐上一轮存档，避免上游迭代造成比较口径变化。没有取得可核对的 Git 提交号。文本呈现可能改变空行、缩进或换行形式。[实际运行模块摘要](raw/js.sha256) 记录还原后的文件 SHA-256。这些模块仅在临时目录执行，附带的脚本可从上游仓库准备所需源文件。

Json 的 JavaScript 超长字符串行未在网页中显示。使用同仓库 [C++ 测试数据](https://github.com/smarr/are-we-fast-yet/blob/master/benchmarks/C%2B%2B/src/json.h) 中分段保存的 RAP 文本，还原成 JavaScript 字符串字面量，并将同一份 25,820 字节输入交给坤和 C 程序。检查文件的 [SHA-256](raw/input.sha256)、根对象、head 对象及 operations 数组的 156 项。其余解析代码沿用上游手写 JavaScript 解析器。坤语言使用自身标准库 std.json，可能进入其内置原生路径。C 版独立实现递归下降，生成完整节点树和对象键，标量保留原文切片，未开发任意 Unicode 转义的通用转换接口。这里比较的是三种解析方案的用时。所有 C 对照均在独立进程执行，未链接进坤程序。NBody 和 CD 使用坤标准库 std.math。

[JS 驱动](js-run.cjs) 在常驻 Node 进程里调用每个上游模块的 innerBenchmarkLoop，保留原始正确性检查，并取回校验值。坤和 C 对照独立实现。C 对照采用与坤移植相近的算法和数据布局，数组分配、字段宽度和内存回收由对应语言实现。NBody、Mandelbrot 和 CD 的数字还受数学库、浮点求值路径影响。下表的 full 表示保留所选参数的核心算法和检查，adapted 表示有数据结构、算法细节或容差调整。尤其是 CD、Havlak、Storage 和涉及对象表示的项目，差值无法单独归因于语言引擎。Storage 的 GC 保活范围不同，CD 利用轨迹特征简化了空间查找。Havlak 完成 1 次小图、1 次主识别和 50 次重复识别，验证 1605 个循环和 5213 个节点。

## 测量方式

Linux x86-64 / WSL。Node v24.19.0，V8 13.6.233.17-node.51。C 采用 GCC 13.3，参数见 [build-c.sh](build-c.sh)。坤使用 register 后端和 B-29 默认优化开关。构建强制使用可适用的坤编译步骤，启用 KUN_NATIVE_PASSES=required 和 KUN_PASS_TRACE=1。每项构建日志均核对 Graph.live 和 Flow.decode 使用坤实现。每个实际进入 SSA 的候选另记录 engine=kun。没有这种候选的程序可能不会请求 SSA。编译器跟踪不进入被测程序。三种引擎均重新执行，每个项目按 V8、坤、C 顺序分别测量。正式测量后，发行包的编译器清单共 COMPILER_FILES 个文件通过 SHA-256 校验。清单摘要记录在 [environment.json](raw/environment.json) 中。编译日志、逐批原始纳秒数和输出均在 [raw](raw) 中。

- 待测进程绑在逻辑 CPU 2，控制器在 CPU 3。不同引擎顺序测量。其他核心同时有任务，没有锁定主频。
- 每项每个引擎启动一次，预热 4 批，正式测 7 批。同一项目每批执行相同次数。初始化工作负载中的数据结构、求解及结果检查均在计时中。启动、编译和一次性读取 RAP 在热身前或热身阶段。
- 控制器用 perf_counter_ns 测量从写入三字节请求到收完校验和一行的墙钟时间。含一次管道往返，不另扣除固定开销。每一批均校验输出，取 7 个正式批次中位数再除以批内次数。表内为**单次工作负载毫秒**。对于非常短的 C 或 JS 内核，管道开销和调度噪声占比更高。
- NBody 的 JS 实现先按上游规则精确比对。三方批量比对用总能量乘 10⁹ 后向零截断的整数。另做一次不计时的 [完整精度比对](raw/NBody.energy.json)，坤语言结果为 N_BODY_VALUE，与上游值相差 N_BODY_ULP ULP，绝对误差为 N_BODY_ERROR。因此该项采用数值容差，不宣称逐位一致。

## 额外正确性检查

[verify.py](verify.py) 在正式测量之外检查了 46 组程序和规模。各组比较 V8、坤、C 优化版、开启 AddressSanitizer 及 UndefinedBehaviorSanitizer 的 C 调试版，结果一致，未报告内存或未定义行为错误。完整输入及逐项输出见 [cross-check.json](raw/cross-check.json)。下表仍只计 14 组规定规模的时间。

| 程序 | 复核组数 | 输入范围 |
|---|---:|---|
| Mandelbrot | 13 | 从 1 到 2800 的全部上游校验尺寸 |
| CD | 7 | 2 至 1000 架飞机，均为 200 帧 |
| Havlak | 5 | 从 1 到 15000 次小图识别 |
| NBody | 6 | 1 到 40000 步，按相同能量整数规则 |
| DeltaBlue | 6 | 1 到 5000 个约束规模 |
| 其他 9 项 | 9 | 各 1 个固定工作量 |

## 结果

TABLE

## 复现

只核验交付数据时，在本目录运行 `python3 audit.py`。不需要联网、编译器或重新执行基准。它核对 [SHA256SUMS](SHA256SUMS)、全部 462 个批次的输出、42 个中位数和 46 组差分签名。实验环境记录在 [environment.json](raw/environment.json) 中。

在本目录的单独副本运行下列命令，避免重测覆盖原始记录。把 P 指向 Linux 版工具链根目录，PATH 中需包含 Node 24、Python 3、GCC 和 taskset。额外检查还需要 GCC 的 ASan 和 UBSan 运行库。按主机可用核心号替换 CPU 2、3。

```bash
export P=/path/to/Kun-Chicken-0.31.0
export TMPDIR="$(mktemp -d)"
export KUN_CACHE_DIR="$TMPDIR/cache"
export PYTHONDONTWRITEBYTECODE=1
export CPU=2
# 已有上游仓库时可设置 AWFY=/path/to/are-we-fast-yet 并 export
taskset -c 3 bash run-all.sh
```

prepare.py 默认从 upstream master 读取，亦可用 AWFY_REV 指定提交或标签。脚本可按记录还原网页渲染时的空行。如果还原后源文本哈希仍不同，脚本会报错。人工核验所用版本和空白差异后，可在单独实验中设置 AWFY_ACCEPT_CHANGES=1。RAP 输入摘要仍须匹配。时间数据脚本用 [measure.py](measure.py) 内的 spec 确定每个工作量和签名。程序主体在 [kun](kun)，[main.inc](main.inc) 是共用的批处理入口。C 程序在 [c](c)，C 版的存储测试用 calloc/free。C 的主入口为 driver.c，另外三项使用 extra.c。
"""
energy=json.loads(Path('raw/NBody.energy.json').read_text())
intro=intro.replace('N_BODY_VALUE',str(energy['kun_energy'])).replace('N_BODY_ULP',str(energy['ulp_distance'])).replace('N_BODY_ERROR',str(energy['absolute_error']))
intro=intro.replace('COMPILER_FILES',str(json.loads(Path('raw/environment.json').read_text()).get('compiler_manifest_files','若干')))
lines=['| 项目 | 口径 | 单次规模 | 每批次数 | Kun ms | V8 ms | C ms | 校验或适配说明 |','|---|---|---|---:|---:|---:|---:|---|']
batches={n:r for n,_,r,_ in spec}
for item in out:
    name=item['name']
    ms=[f"{item[e+'_ms']:.6f}" if item[e+'_ms'] else '—' for e in ('kun','v8','c')]
    lines.append('| '+' | '.join([name,item['kind'],item['scale'],str(batches[name]),*ms,item['note']])+' |')
Path('README.md').write_text(intro.replace('TABLE','\n'.join(lines)))
