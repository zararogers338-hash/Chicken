# 可选 640×480 像素设备与《吞噬造物主》

有桌面的 Linux x86-64，且系统提供 SDL2 运行库（libSDL2-2.0.so.0）时：

    ./bin/creator-eater-window

W/A/S/D 实时转向，P 暂停，R 重开，Q 或关窗退出。初始移动周期 150 ms；每个周期只采纳一次有效转向，不允许直接反向。灰蓝背景、绿色蛇、黄色小鸡、顶部自绘分数、底部红/绿结算提示均由 Chicken 发出的像素构成。没有 SDL2 或显示器时，静态终端版本仍可单独运行。

## 最小设备能力

扩展 47 OPEN → 0/1；48 PIX (x,y,argb)；49 SHOW 提交帧；50 KEY 返回无事件 0、关窗 256、键按下代码或低 16 位键码 | 65536 的抬起事件；51 TICKS 返回单调毫秒；52 WAIT (ms)（最多 60000）；53 FHASH 返回 framebuffer 的 FNV-1a 摘要（非密码校验）；54 CLOSE。静态 seed/egg 没有设备，会拒绝执行设备操作。可选 seed/egg-window 与 SDL2 动态链接，SDL2 不含在包中；它不提供游戏规则、字体、食物或蛇身操作。Chicken 自解释器未接入像素设备。

当前证据：在 SDL2 dummy 驱动完成 640×480 纹理创建、像素写入和提交；同一键序列得到 16 帧，VM 和原生版的每帧摘要逐字相同，重开恢复到同一首帧。本次没有可交互桌面，因此没有声称真人键盘与桌面窗口验收。需要实际桌面才能确认事件映射、焦点和显示体验。

可选设备引导的重建（Linux x86-64 GNU binutils，系统库路径按发行版变化）：

    as --64 --defsym GUI=1 seed/egg.s -o egg-window.o
    ld --build-id=none -z noexecstack \
       --dynamic-linker /lib64/ld-linux-x86-64.so.2 egg-window.o \
       -L/lib/x86_64-linux-gnu -l:libSDL2-2.0.so.0 -o egg-window
