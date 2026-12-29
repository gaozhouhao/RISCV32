# RV32E 逐周期 SystemC 模型

基于 `0b68e92` 的 `ysyx_25120302`。独立程序 `build/rv32sc` 使用 C++17 和 SystemC 执行二进制镜像，无需加载 RTL、NEMU 或执行轨迹。两个验证程序会再并行推进一份 Verilator RTL，并在首个不一致周期停止。设计问题与测量结果见 [CPU 审查](REVIEW.md)。

## 快速开始

在云机的 Bash 中运行以下命令。

```bash
source /workspace/.riscv32/env.sh
cd /workspace/RISCV32/systemc
make deps
make -j2 check
build/rv32sc build/npc/pipeline.bin --trace build/pipeline.csv
build/rv32sc build/cache/pipeline.bin --cache --latency 8
```

- `make deps` 为 Debian 13 amd64 在 `build/deps` 中安装经 SHA-256 校验的 SystemC 3.0.1。已有系统级 SystemC 开发库时可以跳过这一步。先单独执行此目标，以便下一次 make 检测本地路径。
- `make` 只构建独立模型。其他环境可通过 pkg-config 或 `SC_FLAGS` 指定与 C++17 ABI 匹配的头文件和库。
- `make check` 构建模型和两份 RTL，对照定向测试。需要 Python 3、Verilator（已测 5.032）和 RISC-V GCC/Binutils（已测 14.2/2.44，可设 `CROSS_COMPILE`）。验证器依赖 Verilator 的内部信号名，升级时须核对 `rtl.cpp`。
- `make regression` 额外对照现有的 RV32E 架构测试镜像。云机上如缺镜像，先在仓库根目录执行 `rv32 check`。测试脚本按 `riscv-arch-test-am/riscv-test-suite/rv32e_m/E/src` 枚举用例，测试集为空或缺少任一镜像均失败。详细日志位于 `build/{npc,cache}/regression.log`。
- 当前 RTL 有已知缺陷。`make check` 区分正常结束、程序报错、超时、逐拍不符。负向测试需要符合指定退出码和 CSV 中的故障特征才会报告 `REPRODUCED`。修复 RTL 后需将相应测试改成正常通过的断言。

## 运行与探索

输入为链接到 `0x80000000` 的小端裸二进制，RAM 为 16 MiB，剩余空间清零。遇到提交的 EBREAK 停止，用 x10 判定返回值。请在手写程序末尾放置 NOP 供投机取指，RTL 内部会对取回全零指令报错。程序从第一个非复位上升沿开始计数，包含最后一条 EBREAK。SystemC 时钟周期 2 ns 只用于调度，不代表可综合频率。

| 参数 | 语义 |
|---|---|
| 默认 | 独立 NPC，取指直连共享读仲裁器 |
| `--cache` | 切换到带 I-cache 的取指路径，默认 4 行，每行 16 B，直接映射 |
| `--lines N` | 缓存行数，需开启缓存 |
| `--latency N` | 外部 RAM 从 AR 握手到第一拍 R 的周期数，默认 1，后续连续返回，需开启缓存 |
| `--bp N` | 条件分支预测表项数，默认 32，0 表示总预测顺序执行 |
| `--split-store` | 外部 RAM 先接收 AW，下一拍接收 W，用于复现写通道死锁 |
| `--max N` | 最大执行周期，默认 10000000 |
| `--trace FILE` | 将逐拍信号写入 CSV，会覆盖同名文件 |

```bash
img=../riscv-arch-test-am/build/add-01-riscv32e-npc.bin
build/npc/Vcpu "$img"                     # 对照独立 NPC
build/cache/Vcpu "$img" --latency 8       # 对照带缓存的 CPU 顶层
for lines in 4 8 16; do
    build/rv32sc "$img" --cache --latency 8 --lines "$lines"
done
```

预测器和缓存的非默认容量只在独立模型中提供，验证程序会拒绝与 RTL 参数不符的运行。输出中 `raw` 和 `decode_wait` 分别统计 RAW 停顿和 ID 有效但 EX 未就绪的周期，两者可重叠。`mispred` 只统计条件分支，`redirects` 还含跳转和异常。`hits/misses` 统计被缓存接收的请求，包含被丢弃的错误路径。返回码 0 表示正常结束，1 为非零 x10，2 为超时，3 为逐拍差异，4 为参数或运行异常。

## 对照边界

- [core.hpp](core.hpp) 和 [core.cpp](core.cpp) 实现由上升沿触发的 SystemC 模块。IF/ID、ID/EX、EX/LS、LS/WB 四个槽位从本拍状态计算下一拍。执行时选择前递或等待，写回处理 CSR 与异常。读仲裁先寄存授权，LSU 优先。取指重定向后仍排空已发出的请求。缓存按四拍填充，读首拍延迟可调。
- [rtl.cpp](rtl.cpp) 使用单独的 RAM 和 RTL 引脚驱动的响应器。两个实例只共享初始镜像内容与测试参数。两者均先经历 31 个复位上升沿。CSV 每行对应一个非复位上升沿，流水线和总线信号在沿前采样，GPR 和 CSR 在沿后比较。空槽 PC、未写回的数据等无效字段归零。GPR 全量参与比较，CSV 仅记录写回增量。数字为十进制。
- `f/d/x` 表示前三个流水线边界，`commit` 表示写回提交。`ar/r/aw/w/b` 表示对应通道完成握手。`grant/owner` 的 0、1、2 分别表示空闲、数据、取指。状态编号见 [core.hpp](core.hpp)。支持串口写及 CLINT 计时器读，NPC 和缓存配置的计时器基址分别为 `0xa0000000`、`0x02000000`。
- 缓存验证取 `ARCH_YSYXSOC` 下的 CPU 顶层并覆盖复位地址，以便共用同一镜像。外部以确定性 RAM 代替 Flash、SDRAM 控制器和其他 SoC 设备。RAM 按整字读和 WSTRB 写，故会容忍现有的 AXI 尺寸问题。没有验证任意 AXI 背压、总线错误、外部中断、完整 SoC 启动、越界寄存器或所有非法编码。逐拍一致仅覆盖已测程序、配置与观测信号，不能证明 ISA 合规性。
