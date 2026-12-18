# std.datetime · 日历和时间戳

日期时间模块使用向前延伸的公历，支持 0001 至 9999 年。时间点用有符号整数表示，单位是自 1970-01-01T00:00:00Z 起的毫秒。偏移量用分钟表示，东八区为 480，西五区为 -300。

## 跨过午夜

在发行包目录执行 `./bin/kun run examples/datetime.kun`。

```text
import std.datetime

fn main() {
    match datetime.parse("2024-03-01T00:30:00.125+08:00") {
        Err(reason) => println(reason)
        Ok(ms) => {
            println(ms)
            match datetime.utc(ms) {
                Ok(t) => println(t)
                Err(why) => println(why)
            }
            match datetime.weekday(ms, 480) {
                Ok(day) => println(day)
                Err(why) => println(why)
            }
        }
    }
}
```

上例先将东八区时间转换成毫秒，再输出 UTC 时间 `2024-02-29T16:30:00.125Z`。当地日期为星期五，最后输出 5。这个转换同时跨过了午夜、月界和闰日。

## 接口

| 调用 | 返回值 | 说明 |
|---|---|---|
| `datetime.now_ms()` | int | 使用 std.os 读取系统当前 Unix 毫秒。测量执行耗时用 os.monotonic_ms() |
| `datetime.parse(s)` | Result<int, string> | 解析日期或带时差的时间戳 |
| `datetime.format(ms, offset)` | Result<string, string> | 按指定的固定 UTC 偏移量输出，始终保留三位毫秒 |
| `datetime.utc(ms)` | Result<string, string> | 相当于 offset 为 0 的 format |
| `datetime.weekday(ms, offset)` | Result<int, string> | 返回指定当地日期的星期序号，星期一为 1，星期日为 7 |
| `datetime.is_leap(year)` | bool | 判断公历闰年，超出范围时为 false |
| `datetime.days_in_month(year, month)` | int | 返回当月实际天数，月份从 1 开始，非法输入为 0 |

## 解析规则

- 单独的 YYYY-MM-DD 表示当天 UTC 零点。
- 带时间时使用 YYYY-MM-DDThh:mm:ss，后面可跟 1 至 3 位小数，再写大写 Z 或 ±HH:MM。必须提供时区。偏移绝对值不超过 23:59。
- 不支持闰秒、24 点表示法或四位以上小数。非法日期、缺少时区或转换后越界会返回 Err。UTC 与目标时差下的日期都要落在支持范围内。
- 所有计算按固定偏移进行。城市时区、历史夏令时规则以及自然语言日期暂未提供。

运行 `sh tests/datetime19.sh` 可检查 205 组日期的格式化、星期序号和解析回转，同时与独立日历实现对照。测试涵盖纪元前时间、边界年份和不合法输入。
