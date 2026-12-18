# 0.10：有符号定点与二维引力

## 使用

    ./bin/three-suns
    ./bin/gravity-test
    cat stdlib/numerics.chh stdlib/fixed12.chh stdlib/gravity2d.chh examples/three-suns.chh > my-suns.chh
    ./bin/chicken format my-suns.chh > my-suns.chh4
    ./bin/chicken build my-suns.chh4 ./my-suns
    ./my-suns

不需要 Python、C/C++ 或外部计算库。预编译原生程序面向 Linux x86-64；.chh4 可由本包的 Chicken VM 执行。可读 HCL 的整数字面量尚不能写完整 u64，示例用短字面量及算术组合常数。

## API

- 约定 1.0 编码为 10^12，实际可表示范围约 ±9.22×10^6。负数用二补码储存，最小 int64 保留。f_add / f_sub 检查范围；f_mul / f_div / f_scale 的结果朝零截断；f_sqrt 在同尺度向下取整；f_print 输出带符号的 12 位定点值。除零、溢出、负数开根等退出 65。显示 12 位不等于模拟有 12 位精度。
- g_accel(n, state, accel) 初始化或刷新力缓存；g_step(n, state, accel, dt) 就地推进一个正步长。state 是长 5n 的数组，逐体排列 x、y、vx、vy、GM；accel 是独立的长 2n 数组。改变状态后需重新计算力缓存。调用者选一致的长度、时间及 GM 单位，不能混用物理尺度。重合或距离过小以至定点平方距离变成零时拒绝积分。
- g_min_dist2(n, state) 返回当前最小平方距离，要求至少两个天体。引力求和每步 O(n²)，内部常量空间；使用速度 Verlet（半步加速、一步位移、半步加速）。
- 点质量积分器不处理碰撞、合并或潮汐；三太阳程序在各步端点检查最小距离，触发后线性插值。它不保证捕获一步内掠过又分开的事件，也不提供一般 N 体的严格误差界。近距离应重新选择尺度、减小步长并检查收敛。

## 验证

长度取 0.2 AU，时间取日，使用 [JPL Astrodynamic Parameters](https://ssd.jpl.nasa.gov/astro_par.html) 的 AU、日和太阳 GM，采用 695700 km 太阳半径。三个同质量天体静止且保持等边对称，边长 a 满足 a'' = −3 GM/a²。从能量积分可直接得到接触时间：

    sqrt(a0^3 / (6 GM)) * (acos(sqrt(x)) + sqrt(x(1−x)))
    x = 2 R / a0

解析参考值 3.319929024627 天只参与误差显示和断言，不参与积分。六个步长各自从初始状态出发，绝对误差依次约为 68.42、17.68、4.99、1.14、0.24、0.045 秒。圆形双体回归另行检查一圈后的半径、速度及对称性。两项回归都比较原生与 VM 的逐字节输出。
