# std.net · TCP 连接与收发

坤语言 0.18 提供面向 Linux x86-64 的 IPv4 TCP 流接口。监听地址固定为本机 `127.0.0.1`。客户端接受点分十进制 IPv4 地址和 `localhost`，后者直接使用回环地址。没有隐式 DNS 查询。HTTP 协议解析见 [std.http](http.md)。当前不提供 IPv6、UDP 和 TLS。

## 在同一台机器上试一次

在发行包根目录运行下面的程序，无需手工选择端口，也不需要另开终端。

```sh
./bin/kun run examples/net-loopback.kun
```

预期输出如下。

```text
收到鸟名：游隼
观测数量：42
```

[完整示例](../examples/net-loopback.kun)先用 `net.listen(0)` 申请一个临时端口。监听套接字已经就绪，因此客户端能先发起连接，再由同一进程调用 `net.accept` 取出等待连接。连接建立后，程序关闭监听套接字，保留一对可以双向收发的 TCP 套接字。

```text
let listener = net.listen(0)
if listener < 0 { exit(1) }
let port = net.port(listener)
let client = net.connect("localhost", port)
if client < 0 { net.close(listener); exit(2) }
let server = net.accept(listener)
net.close(listener)
if server < 0 { net.close(client); exit(3) }
```

文件顶部要写 `import std.net`。上面是连接阶段的片段，收发完成后请分别关闭 `client` 和 `server`。如果希望拆成两个程序，服务端可在接受连接之前输出 `port`，本机客户端用相同的端口号连接。

## 接口

表中 `fd`、`port`、`limit`、`n` 与 `ms` 的类型为 `int`，`host` 和 `data` 的类型为 `string`。所有返回 `int` 的接口使用负数报告错误。

| 调用 | 成功时的结果 |
|---|---|
| `net.listen(port)` | 在本机监听，返回监听套接字。0 表示自动选择端口，其他有效端口为 1 至 65535 |
| `net.port(fd)` | 返回本地端口，可以查询监听或已连接的套接字 |
| `net.connect(host, port)` | 返回已连接的客户端套接字。点分十进制地址必须有四段，每段为 0 至 255，不接受多余的前导零 |
| `net.accept(fd)` | 等待一个客户端，返回新的连接套接字。监听套接字仍可继续接受连接 |
| `net.send(fd, data)` | 发送全部数据后返回字节数。单次最多 65536 字节，支持空串和内嵌 NUL |
| `net.recv(fd, limit)` | 返回 `Result<string, string>`。读取最多 limit 字节，收到多少就返回多少。`Ok("")` 表示已读完对端写入的数据且对端已关闭写方向 |
| `net.recv_exact(fd, n)` | 返回 `Result<string, string>`。重复读取直到收到恰好 n 字节。对端提前关闭则返回 `Err("unexpected end of stream")` |
| `net.timeout(fd, ms)` | 更新套接字后续阻塞读写的等待时间，成功返回 0。接受 1 至 60000 毫秒 |
| `net.shutdown_write(fd)` | 关闭本端写方向，仍可读取对端回复，成功返回 0 |
| `net.close(fd)` | 释放套接字，成功返回 0。此后不再使用该编号 |

## 流、长度与出错后的处理

TCP 保持字节顺序。一次发送可能分成多次收到，一次接收也可能读到两次发送的数据。两种接收接口的长度参数均为 **1 至 65536 字节**。例如“游隼”占 6 个 UTF-8 字节。固定长度的协议可以这样读取：

```text
match net.recv_exact(server, len("游隼")) {
    Ok(name) => println(name)
    Err(reason) => println(reason)
}
```

返回的字符串按字节保存，可以包含任意二进制数据。一段数据可能刚好截在多字节字符中间。处理文本时应先拼齐协议规定的数据，再调用 `std.string` 做 UTF-8 校验。只有在协议已知消息长度时，才使用固定长度读取。若约定以 EOF 表示请求结束，客户端可以发送完请求后调用 `net.shutdown_write(client)`，继续等待服务端回复。

监听、连接和新接受的套接字默认等待 5000 毫秒。监听超时影响 `accept`，已接受的连接单独设置。超时针对每次阻塞操作，整个消息持续收到少量数据时，总等待时间可以超过这个数值。接收超时返回 `Err("receive timeout")`，无效描述符返回 `Err("invalid TCP socket")`。长度错误返回 `Err("invalid receive size")`。

常见整数错误包括 `-9`（无效描述符）、`-11`（等待超时或暂不可用）、`-22`（参数无效）、`-32`（写方向已关闭）、`-90`（数据过长）、`-98`（端口已占用）、`-110`（连接超时）和 `-111`（连接被拒绝）。发送使用 MSG_NOSIGNAL，写入已断开的连接会返回错误。完整发送或定长接收失败时，可能已经传输了部分数据。建议关闭该连接，由应用协议决定如何重试。

套接字描述符范围为 3 至 1023，属于进程资源。KFC 不会替程序关闭它们。每个成功创建或接受的套接字都应在成功和出错路径上释放。子进程若继承了描述符，也需要关闭不用的副本。关闭后编号可能被操作系统复用。

## 运行与复查

实际网络操作由随包的 Linux 系统运行时完成。通过 `bin/kun run` 或 `bin/kun build` 启动程序，编译出的独立 ELF 可以直接运行。原始 `seed/egg` 不提供系统通道。运行这些 TCP 程序不需要 Python。

在发行包根目录执行 `sh tests/net18.sh`。测试只使用 IPv4 回环，包括 VM 与原生 ELF、端口冲突、超时、半关闭、读写错误以及一个独立的 Python 测试客户端。客户端把包含 UTF-8、零字节和任意二进制值的 65536 字节数据拆开发送，随后逐字节检验回复。
