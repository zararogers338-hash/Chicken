# std.http · 用坤语言收发 HTTP 消息

0.19 的 `std.http` 基于 [std.net](net.md)。客户端可以发送 GET 和 POST，服务端能够读入一次请求并写回一次应答。库采用阻塞式通信，每次请求使用一条新的 TCP 连接。示例只访问本机 IPv4 回环地址。

## 先跑一个完整示例

在发行包根目录执行以下命令。

```sh
./bin/kun run examples/http-loopback.kun
```

预期结果如下。

```text
查询鸟种 游隼
HTTP 200
{"count":5}
```

[示例源码](../examples/http-loopback.kun)先在本机申请一个临时端口。子进程接收 POST 请求，验证请求的路径、媒体类型和鸟名，返回一条固定的 JSON 示例回复。父进程接收回复，打印状态码和正文。运行该示例时请选择普通运行模式，调试器不允许创建子进程。

## 写一个只回答一次的服务

将以下代码保存为 `server.kun`，在终端运行 `./bin/kun run server.kun`。程序会显示端口。打开浏览器访问 `http://127.0.0.1:端口/bird`，将其中的“端口”换成实际数字。示例把接收连接的等待时间设置为 60 秒，应答完成后退出。

```text
import std.net
import std.http

fn main() {
    let listener = net.listen(0)
    if listener < 0 { println("监听失败"); exit(1) }
    net.timeout(listener, 60000)
    print("端口 ")
    println(net.port(listener))
    let peer = net.accept(listener)
    net.close(listener)
    if peer < 0 { println("未收到连接"); exit(2) }
    let sent = 0
    match http.read_request(peer) {
        Ok(req) => {
            if req.method == "GET" && req.path == "/bird" {
                sent = http.reply(peer, 200, "text/plain; charset=utf-8", "游隼")
            } else {
                sent = http.reply(peer, 404, "text/plain", "missing")
            }
        }
        Err(reason) => {
            println(reason)
            sent = http.reply(peer, 400, "text/plain", "bad request")
        }
    }
    net.close(peer)
    if sent < 0 { exit(3) }
}
```

## 客户端与服务端接口

| 调用 | 返回值 | 说明 |
|---|---|---|
| `http.get(host, port, path)` | `Result<http_message, string>` | 发起 GET，读取回复后关闭连接 |
| `http.post(host, port, path, content_type, body)` | `Result<http_message, string>` | 发起 POST，自动计算正文的字节数 |
| `http.read_request(fd)` | `Result<http_message, string>` | 读取已连接套接字上的请求，由调用者负责关闭 |
| `http.reply(fd, status, content_type, body)` | `int` | 发送回复，成功为 0，失败为负数。由调用者关闭连接 |
| `http.header(message, name)` | `string` | 字段名不区分大小写，返回首个值，找不到时返回空串 |

`host` 接受 `"localhost"` 或点分十进制 IPv4 字符串。端口是 1 至 65535 之间的整数。路径以斜线开始，包含查询字符串，例如 `"/bird?id=42"`。含非 ASCII 字符时，先按 UTF-8 做百分号编码。路径上限为 4096 字节，禁止空格、控制字符、片段标识符和无效的百分号编码。

客户端把成功解析到的 404 或 500 等响应作为 `Ok` 返回，调用者应自行检查 `status`。连接失败、帧不完整、长度超限等情况返回 `Err`。示例中的 `port` 应传入一个已经在本机监听的端口。

```text
import std.http

fn query(port: int) {
    match http.get("localhost", port, "/bird") {
        Ok(response) => {
            if response.status == 200 { println(response.body) }
            else { println(response.status) }
        }
        Err(reason) => println(reason)
    }
}
```

## 如何读取消息

`http_message` 有六个字段。请求的 `method` 是请求方法，`path` 保留路径与查询参数，`status` 为 0。响应的 `status` 是状态码，`method` 和 `path` 为空串。`content_type` 是 Content-Type 字段值，`headers` 保存原始头字段行及其 CRLF，`body` 是解帧后的正文字节串。消息头不包括起始行、结束空行和分块尾字段。

正文可以包含 NUL、非文本字节和分在不同 TCP 数据块中的 UTF-8 字符。若需要按字符处理来自网络的文本，可以先用 `string.valid` 验证。JSON 回复请通过 [std.json](json.md) 处理，HTTP 模块本身不解释正文内容。

## 通信约束

- 发送 HTTP/1.1 消息并写明 `Connection: close`。读入时支持 HTTP/1.0 和 HTTP/1.1，支持 Content-Length、HTTP/1.1 分块传输，以及通过关闭连接结束的响应。没有长度或分块标记的请求按空正文处理。不复用连接，也不提供管线化请求。
- 起始行与头字段合计最多 8192 字节。头部只接受 ASCII 及字段值中的水平制表符，换行必须是 CRLF。HTTP/1.1 请求需提供 Host。拒绝重复长度、重复分块标记、同时提供两种长度定界、非法字段名等情况。
- 解帧后的正文最多 65536 字节。使用 chunked 时，对分块长度行和尾字段另设合计 8192 字节的预算。忽略语法合法的分块扩展和普通尾字段。客户端支持跳过至多八条临时响应。服务端不支持 Expect 或协议升级。
- POST 和回复的媒体类型必须是 1 至 256 字节的可打印 ASCII。状态码支持 200 至 599。204、205、304 响应只接受空正文。若 `reply` 返回 -22，请检查参数；-90 表示正文过长。底层套接字发送出错也会返回负值。
- 套接字默认每次阻塞操作超时约 5 秒。服务端可在读取前通过 `net.timeout(peer, ms)` 更改。该限制作用于单次操作，整个请求耗时可能更长。无 TLS、DNS、自动重定向、内容解压或持久连接管理。仅在可信网络中传输非敏感内容。
- 在发行包根目录运行 `sh tests/http19.sh`，可验证虚拟机的父子进程示例，以及原生应用和独立 Python 测试端的本地互通。测试覆盖分段读取、二进制回传、分块边界、临时响应、超时与非法消息恢复。
