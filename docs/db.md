# std.db · SQLite 数据库

在源文件开头写 `import std.db`。Linux x86-64 运行时在第一次打开数据库时加载系统的 `libsqlite3.so.0`，只使用 SQLite C 接口。无需单独启动数据库服务器。Ubuntu 上的运行库软件包名为 `libsqlite3-0`。如果库缺失或所需函数不完整，`db.open` 返回负值，`db.error()` 给出原因。未打开数据库的程序无需加载 SQLite。

## 从观测记录开始

在发行包根目录运行以下命令。

```sh
./bin/kun run examples/db-birds.kun
```

[示例源码](../examples/db-birds.kun)先用 `:memory:` 创建临时数据库，接着在同一个事务里插入两条信天翁的记录，最后按鸟名查询总数。输出为“信天翁：5 只”。关闭连接后，内存数据库会消失。

要把数据保存到文件，可以使用下面的完整程序。相对路径以进程当前工作目录为准。首次运行时它会创建 `visits.sqlite3`。重复运行会再插入一行，查询结果依次为 1、2、3。用已有数据库做试验前，请先确认表名与表结构。

```text
import std.db

fn require(ok: bool) {
    if !ok {
        println(db.error())
        exit(1)
    }
}

fn main() {
    let h = db.open("visits.sqlite3")
    require(h > 0)
    require(db.exec(h, "CREATE TABLE IF NOT EXISTS visits(name TEXT NOT NULL)") == 0)
    let put = db.prepare(h, "INSERT INTO visits VALUES (?)")
    require(put > 0)
    require(db.bind_text(put, 1, "游隼") == 0)
    require(db.step(put) == 0)
    require(db.finalize(put) == 0)

    let count = db.prepare(h, "SELECT COUNT(*) FROM visits WHERE name = ?")
    require(count > 0)
    require(db.bind_text(count, 1, "游隼") == 0)
    require(db.step(count) == 1)
    match db.column_int(count, 0) {
        Ok(n) => println(n)
        Err(why) => println(why)
    }
    require(db.finalize(count) == 0)
    require(db.close(h) == 0)
}
```

## 调用顺序和错误处理

- `db.open` 和 `db.prepare` 成功时返回正整数句柄。其余状态接口一般成功时返回 0。`db.step` 额外使用 1 表示有一行可读。所有这些调用失败时返回负值。
- `db.error()` 读取当前进程中最近一次数据库操作的错误信息。清理资源等其他数据库操作会清除旧错误，故应在调用它们之前把错误存入局部变量。读列和 `db.last_id` 自带 `Result`，可直接用 `match` 处理。
- SQL 语句只允许一条。请用 `?` 绑定外部传入的值，避免把输入直接拼进 SQL。占位符不能替换表名或列名；这些标识符需要应用自行从可信集合选择。SQL 本身应来自可信代码。
- 推荐一直使用连续的 `?`。绑定的参数号从 **1** 开始，结果列号从 **0** 开始。所有参数都要显式绑定，包括 NULL。如果使用 `?3` 这样的编号，编号 1 和 2 也必须绑定。
- 对于查询，在 `db.step(s) == 1` 时读取当前行，再调用一次 `db.step(s)` 取得下一行。返回 0 表示正常结束。负值是错误，应在清理语句前报告。每次成功读取的字符串和 BLOB 都已复制到 Kun，进入下一行后仍然可用。
- 完成或失败的语句须先 `db.reset(s)` 再重用。它会清空所有绑定，下一次执行要重新传参。显式调用 `db.finalize(s)` 释放语句。等全部语句都已释放，再 `db.close(h)`。尚有语句时关闭会失败，原连接仍然可用。KFC 不会代替程序关闭 SQLite 资源。

## 连接与语句

| 调用 | 结果或行为 |
|---|---|
| `db.open(path)` | 打开或创建 SQLite 文件。特殊路径 `:memory:` 创建独立的内存数据库 |
| `db.close(h)` | 关闭连接。未提交的事务由 SQLite 回滚 |
| `db.exec(h, sql)` | 执行不带参数且不返回结果行的单条语句 |
| `db.prepare(h, sql)` | 创建语句句柄，用于查询、参数化写入或带 RETURNING 的写入 |
| `db.begin(h)`、`db.commit(h)`、`db.rollback(h)` | 开始、提交、回滚事务。写入失败时由应用决定是否回滚 |
| `db.changes(h)` | 最近一次 INSERT、UPDATE 或 DELETE 直接影响的行数 |
| `db.last_id(h)` | 返回 `Result<int, string>`，值为该连接最近插入的 rowid，尚未插入时为 0 |
| `db.step(s)` | 1 表示有行，0 表示完成，负值表示失败 |
| `db.reset(s)` | 回到可执行状态并清除全部参数 |
| `db.finalize(s)` | 释放语句。执行错误由 step 报告 |
| `db.error()` | 取最近一次操作的错误消息，成功后为空字符串 |

## 参数与列

| 类型 | 绑定参数 | 读取值 |
|---|---|---|
| INTEGER | `db.bind_int(s, i, n)` | `db.column_int(s, col)` 返回 `Result<int, string>` |
| REAL | `db.bind_float(s, i, x)` | `db.column_float(s, col)` 返回 `Result<float, string>` |
| TEXT | `db.bind_text(s, i, text)` | `db.column_text(s, col)` 返回 `Result<string, string>` |
| BLOB | `db.bind_blob(s, i, bytestring)` | `db.column_blob(s, col)` 返回 `Result<string, string>`，按原始字节使用 |
| NULL | `db.bind_null(s, i)` | `db.is_null(s, col)` 返回 bool |

`db.column_count(s)` 给出列数，`db.column_name(s, col)` 返回 `Result<string, string>`。二者可在第一次 step 前使用。列类型必须在有当前行时查询。`db.column_type(s, col)` 的结果 1、2、3、4、5 依次对应 INTEGER、REAL、TEXT、BLOB 和 NULL。列号无效时返回负值。对于无效列，`is_null` 返回 false；若要区分无效列与非空值，请先检查 `column_type`。

整数保留完整的带符号 64 位范围，浮点数使用有限 binary64。读取浮点数也接受 INTEGER，超过 binary64 精度的整数可能被舍入。其他类型不匹配、列值为 NULL、非法 UTF-8 文本或结果过大时返回 Err。文本与 BLOB 都保留内嵌零字节。需要显式类型转换时可以在 SQL 中使用 CAST。

## 容量与进程

- 每进程最多 16 个打开的连接、128 个未释放语句，每条语句最多 128 个参数。文件路径为 1 至 4095 个 UTF-8 字节。文件路径和 SQL 中不能含 NUL。
- 单条 SQL 和单个文本或 BLOB 参数各不超过 65532 字节，读取单个文本或 BLOB 上限为 65536 字节。SQLite 的单值与编码行长度上限在本实现中设为 16 MiB。繁忙等待超时为 1500 毫秒，调用者需处理并发写入冲突。
- 在 `task.fork()` 前请释放语句并关闭所有 SQLite 连接。若父进程仍持有连接，子进程会拒绝所有数据库访问，包括重新打开数据库。建议先创建进程，再由每个进程打开自己的连接。句柄仅供创建它的进程使用。

运行 `sh tests/db19.sh` 可在临时目录复查虚拟机和原生程序、文件重开、事务、错误恢复、进程隔离与数据类型。测试还会用 Python 自带的 sqlite3 重新打开生成的文件，核对实际内容和 SQLite 完整性。
